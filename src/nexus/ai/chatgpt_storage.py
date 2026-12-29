"""Encrypted local storage for Sign in with ChatGPT credentials.

The database contains only an AES-GCM ciphertext. Its data-encryption key is
stored in the operating-system credential service through ``keyring``. There
is deliberately no plaintext fallback when that service is unavailable.
"""
from __future__ import annotations

from contextlib import contextmanager
import base64
import hashlib
import json
import os
from pathlib import Path
import sqlite3
from threading import RLock
from typing import Iterator
import uuid

_SERVICE = "nexus.local.chatgpt"
_ACCOUNT_PREFIX = "credential-state-key-"
_AAD_PREFIX = b"NEXUS ChatGPT credentials v1\0"
_MAX_STATE_BYTES = 4_000_000


class CredentialStoreError(RuntimeError):
    """Secure credential storage is unavailable or could not be read."""


class ChatGPTCredentialStore:
    """Persist OAuth profiles encrypted at rest, with SQLite writer locking.

    A SQLite ``BEGIN IMMEDIATE`` transaction is held across reads and writes.
    Callers may keep it while refreshing a token to prevent another process
    from racing the rotating refresh token.
    """

    def __init__(self, path: str | Path, *, keyring_module=None) -> None:
        self.path = Path(path).expanduser().resolve()
        self._lock = RLock()
        try:
            if keyring_module is None:
                import keyring as keyring_module  # type: ignore[no-redef]
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        except ImportError as exc:
            raise CredentialStoreError(
                "Install the optional ChatGPT dependencies to enable secure credential storage."
            ) from exc
        self._keyring = keyring_module
        try:
            backend = self._keyring.get_keyring()
            backend_name = type(backend).__name__.casefold()
            if (getattr(backend, "priority", 0) <= 0 or
                    any(marker in backend_name for marker in ("fail", "null", "plaintext", "insecure"))):
                raise CredentialStoreError("No secure operating-system credential store is available.")
        except CredentialStoreError:
            raise
        except Exception as exc:
            raise CredentialStoreError("Could not access the operating-system credential store.") from exc
        self._aesgcm_type = AESGCM
        self._key_account = _ACCOUNT_PREFIX + hashlib.sha256(
            os.fsencode(str(self.path))
        ).hexdigest()[:32]
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if os.name != "nt":
            try:
                self.path.parent.chmod(0o700)
            except OSError:
                pass
        with self.locked_state() as state:
            state.setdefault("version", 1)
            state.setdefault("host_id", "urn:uuid:" + str(uuid.uuid4()))
            state.setdefault("active_profile_id", None)
            state.setdefault("profiles", {})

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=30.0, isolation_level=None)
        connection.execute(
            "CREATE TABLE IF NOT EXISTS credential_state "
            "(singleton INTEGER PRIMARY KEY CHECK(singleton=1), nonce BLOB NOT NULL, ciphertext BLOB NOT NULL)"
        )
        if os.name != "nt":
            try:
                self.path.chmod(0o600)
            except OSError:
                pass
        return connection

    def _aad(self) -> bytes:
        return _AAD_PREFIX + os.fsencode(str(self.path))

    def _get_key(self, *, create: bool) -> bytes:
        try:
            encoded = self._keyring.get_password(_SERVICE, self._key_account)
            if encoded is None:
                if not create:
                    raise CredentialStoreError("The operating-system encryption key is missing.")
                encoded = base64.urlsafe_b64encode(os.urandom(32)).decode("ascii")
                self._keyring.set_password(_SERVICE, self._key_account, encoded)
                # Check that the selected OS backend actually retained the key.
                if self._keyring.get_password(_SERVICE, self._key_account) != encoded:
                    raise CredentialStoreError("The operating-system credential store did not retain the key.")
            key = base64.urlsafe_b64decode(encoded.encode("ascii"))
        except CredentialStoreError:
            raise
        except Exception as exc:
            raise CredentialStoreError("Could not read the operating-system encryption key.") from exc
        if len(key) != 32:
            raise CredentialStoreError("The operating-system encryption key is invalid.")
        return key

    def _read(self, connection: sqlite3.Connection) -> dict:
        row = connection.execute(
            "SELECT nonce, ciphertext FROM credential_state WHERE singleton=1"
        ).fetchone()
        key = self._get_key(create=row is None)
        if row is None:
            return {"version": 1, "host_id": "urn:uuid:" + str(uuid.uuid4()),
                    "active_profile_id": None, "profiles": {}}
        nonce, ciphertext = row
        try:
            plaintext = self._aesgcm_type(key).decrypt(bytes(nonce), bytes(ciphertext), self._aad())
            if len(plaintext) > _MAX_STATE_BYTES:
                raise ValueError("credential state exceeds size limit")
            state = json.loads(plaintext.decode("utf-8"))
        except Exception as exc:
            raise CredentialStoreError("Encrypted ChatGPT credential state could not be verified.") from exc
        if (not isinstance(state, dict) or state.get("version") != 1 or
                not isinstance(state.get("profiles"), dict)):
            raise CredentialStoreError("Encrypted ChatGPT credential state has an invalid schema.")
        return state

    def _write(self, connection: sqlite3.Connection, state: dict) -> None:
        try:
            plaintext = json.dumps(state, ensure_ascii=False, allow_nan=False,
                                   separators=(",", ":")).encode("utf-8")
        except (TypeError, ValueError, UnicodeError, RecursionError) as exc:
            raise CredentialStoreError("Credential state could not be encoded.") from exc
        if len(plaintext) > _MAX_STATE_BYTES:
            raise CredentialStoreError("Credential state exceeds the configured size limit.")
        nonce = os.urandom(12)
        try:
            ciphertext = self._aesgcm_type(self._get_key(create=True)).encrypt(nonce, plaintext, self._aad())
            connection.execute(
                "INSERT INTO credential_state(singleton, nonce, ciphertext) VALUES(1, ?, ?) "
                "ON CONFLICT(singleton) DO UPDATE SET nonce=excluded.nonce, ciphertext=excluded.ciphertext",
                (nonce, ciphertext),
            )
        except CredentialStoreError:
            raise
        except Exception as exc:
            raise CredentialStoreError("Encrypted ChatGPT credential state could not be saved.") from exc

    @contextmanager
    def locked_state(self) -> Iterator[dict]:
        """Yield mutable state while holding the cross-process SQLite write lock."""
        with self._lock:
            connection = self._connect()
            try:
                connection.execute("BEGIN IMMEDIATE")
                state = self._read(connection)
                yield state
                self._write(connection, state)
                connection.commit()
            except BaseException:
                connection.rollback()
                raise
            finally:
                connection.close()

    def snapshot(self) -> dict:
        """Return a decrypted in-memory copy of credential state."""
        with self._lock:
            connection = self._connect()
            try:
                connection.execute("BEGIN")
                state = self._read(connection)
                connection.commit()
                return json.loads(json.dumps(state))
            except BaseException:
                connection.rollback()
                raise
            finally:
                connection.close()
