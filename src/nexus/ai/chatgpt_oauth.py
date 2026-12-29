"""Official Sign in with ChatGPT OAuth and local session management.

This is an independent Python implementation of the documented public-client
flow. It intentionally does not use the OpenAI DevKit source or private APIs.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import base64
import hashlib
import json
import math
import secrets
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from nexus.ai.chatgpt_storage import ChatGPTCredentialStore, CredentialStoreError

AUTH_ORIGIN = "https://auth.openai.com"
API_ORIGIN = "https://api.openai.com"
RESOURCE = "https://api.openai.com/v1"
ISSUER = "https://auth.openai.com"
AUTHORIZE_URL = AUTH_ORIGIN + "/api/accounts/authorize"
TOKEN_URL = AUTH_ORIGIN + "/api/accounts/oauth/token"
DISCOVERY_URL = AUTH_ORIGIN + "/.well-known/openid-configuration"
CLIENT_PLACEHOLDER = "dynamic_agent_client"
AGENT_NAME = "NEXUS"
SCOPES = ("openid", "profile", "email", "offline_access", "resource.invoke",
          "chatgpt.tokens.use.direct")
PLAN_SCOPE = "chatgpt.tokens.use.direct"
MAX_JSON_BYTES = 2_000_000
MAX_MODELS = 5_000
MAX_PROFILES = 20
MAX_ACTIVE_SIGN_INS = 5


class ChatGPTError(RuntimeError):
    """Safe, token-free ChatGPT integration failure."""

    def __init__(self, message: str, *, code: str | None = None,
                 status_code: int | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.status_code = status_code


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _unb64url(value: object, *, maximum: int = 16_384) -> bytes:
    if (not isinstance(value, str) or len(value) > maximum or
            any(char not in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_=" for char in value)):
        raise ValueError("invalid base64url value")
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def create_pkce_pair() -> tuple[str, str]:
    """Return a high-entropy verifier and its base64url S256 challenge."""
    verifier = _b64url(secrets.token_bytes(32))
    challenge = _b64url(hashlib.sha256(verifier.encode("ascii")).digest())
    return verifier, challenge


def build_authorization_url(*, client_id: str, redirect_uri: str, state: str,
                            nonce: str, code_challenge: str, host_id: str,
                            login_hint: str | None = None,
                            id_token_hint: str | None = None,
                            first_registration: bool = False) -> str:
    """Build the documented authorization URL for one local attempt."""
    parts = urllib.parse.urlsplit(redirect_uri)
    if (parts.scheme != "http" or parts.hostname != "127.0.0.1" or not parts.port or
            parts.path != "/auth/callback" or parts.query or parts.fragment or
            parts.username or parts.password):
        raise ValueError("redirect URI must use the documented loopback callback")
    if not isinstance(host_id, str) or not host_id.startswith("urn:uuid:") or len(host_id) > 64:
        raise ValueError("invalid host ID")
    params = {
        "client_id": client_id,
        "ext_agent_host_id": host_id,
        "response_type": "code",
        "redirect_uri": redirect_uri,
        "scope": " ".join(SCOPES),
        "resource": RESOURCE,
        "state": state,
        "nonce": nonce,
        "code_challenge_method": "S256",
        "code_challenge": code_challenge,
    }
    if first_registration:
        params["agent_name_hint"] = AGENT_NAME
    if login_hint:
        params["login_hint"] = login_hint
    if id_token_hint:
        params["id_token_hint"] = id_token_hint
    return AUTHORIZE_URL + "?" + urllib.parse.urlencode(params)


@dataclass(slots=True)
class _Attempt:
    attempt_id: str
    profile_id: str
    client_id: str
    is_new: bool
    redirect_uri: str
    state: str
    nonce: str
    verifier: str
    callback_server: ThreadingHTTPServer
    status: str = "pending"
    error: str | None = None
    created_at: float = field(default_factory=time.time)
    lock: threading.Lock = field(default_factory=threading.Lock)


class ChatGPTAuthManager:
    """Owns account registration, refresh rotation, models, and sign-out."""

    def __init__(self, store: ChatGPTCredentialStore, *, opener=None,
                 browser_open=None, timeout: float = 20.0,
                 callback_timeout: float = 300.0) -> None:
        if not isinstance(store, ChatGPTCredentialStore) and not callable(getattr(store, "snapshot", None)):
            raise ValueError("invalid credential store")
        if (isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or
                not math.isfinite(timeout) or not 0 < timeout <= 60):
            raise ValueError("invalid timeout")
        if (isinstance(callback_timeout, bool) or not isinstance(callback_timeout, (int, float)) or
                not math.isfinite(callback_timeout) or not 30 <= callback_timeout <= 900):
            raise ValueError("invalid callback timeout")
        self.store = store
        self.timeout = float(timeout)
        self.callback_timeout = float(callback_timeout)
        self._opener = opener or urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
        self._browser_open = browser_open or webbrowser.open
        self._discovery_cache: dict | None = None
        self._pending: dict[str, _Attempt] = {}
        self._pending_lock = threading.RLock()
        self._refresh_locks: dict[str, threading.RLock] = {}

    def _discovery(self, *, force: bool = False) -> dict:
        if self._discovery_cache is not None and not force:
            return self._discovery_cache
        data = self._request_json(DISCOVERY_URL)
        if (data.get("issuer") != ISSUER or
                not self._allowed_auth_url(data.get("jwks_uri")) or
                not self._allowed_auth_url(data.get("revocation_endpoint"))):
            raise ChatGPTError("OpenAI returned invalid OAuth service metadata.", code="invalid_metadata")
        # The token endpoint is fixed by the public flow; do not follow a
        # discovery document to an alternate credential destination.
        if data.get("token_endpoint") not in (None, TOKEN_URL):
            raise ChatGPTError("OpenAI returned an unexpected token endpoint.", code="invalid_metadata")
        data["token_endpoint"] = TOKEN_URL
        self._discovery_cache = data
        return data

    @staticmethod
    def _allowed_auth_url(url: object) -> bool:
        if not isinstance(url, str):
            return False
        try:
            parts = urllib.parse.urlsplit(url)
        except ValueError:
            return False
        return (parts.scheme == "https" and parts.hostname == "auth.openai.com" and
                parts.username is None and parts.password is None and not parts.fragment)

    def _request_json(self, url: str, *, data: bytes | None = None,
                      headers: dict[str, str] | None = None,
                      method: str | None = None) -> dict:
        try:
            parts = urllib.parse.urlsplit(url)
            if (parts.scheme != "https" or parts.hostname not in ("auth.openai.com", "api.openai.com") or
                    parts.username is not None or parts.password is not None or parts.fragment):
                raise ValueError("untrusted service URL")
            request = urllib.request.Request(
                url, data=data, headers=headers or {},
                method=method or ("POST" if data is not None else "GET"),
            )
            with self._opener.open(request, timeout=self.timeout) as response:
                raw = response.read(MAX_JSON_BYTES + 1)
            if len(raw) > MAX_JSON_BYTES:
                raise ChatGPTError("OpenAI response exceeds the configured size limit.", code="response_too_large")
            result = json.loads(raw.decode("utf-8"))
        except ChatGPTError:
            raise
        except urllib.error.HTTPError as exc:
            raise self._http_error(exc)
        except (urllib.error.URLError, TimeoutError, OSError, UnicodeError,
                ValueError, json.JSONDecodeError, RecursionError) as exc:
            if isinstance(exc, ValueError) and str(exc) == "untrusted service URL":
                raise ChatGPTError("Untrusted OpenAI service URL.", code="invalid_endpoint") from None
            raise ChatGPTError("OpenAI request failed or returned invalid JSON.", code="network_error") from None
        if not isinstance(result, dict):
            raise ChatGPTError("OpenAI returned an invalid response.", code="invalid_response")
        return result

    @staticmethod
    def _http_error(exc: urllib.error.HTTPError) -> ChatGPTError:
        code = None
        try:
            raw = exc.read(65_537)
            if len(raw) <= 65_536:
                body = json.loads(raw.decode("utf-8"))
                error = body.get("error") if isinstance(body, dict) else None
                candidate = error.get("code") if isinstance(error, dict) else None
                if isinstance(candidate, str) and len(candidate) <= 128:
                    code = candidate
        except Exception:
            pass
        return ChatGPTError("OpenAI returned an HTTP error.", code=code, status_code=exc.code)

    @staticmethod
    def _valid_token_response(data: dict) -> tuple[str, str | None, str, int, tuple[str, ...]]:
        access_token = data.get("access_token")
        refresh_token = data.get("refresh_token")
        id_token = data.get("id_token")
        expires_in = data.get("expires_in")
        raw_scope = data.get("scope", "")
        token_type = data.get("token_type")
        def safe_token(value: object, maximum: int = 32_768) -> bool:
            return (isinstance(value, str) and bool(value) and len(value) <= maximum and value.isascii() and
                    all(33 <= ord(char) <= 126 for char in value))
        if (not safe_token(access_token) or
                (refresh_token is not None and not safe_token(refresh_token)) or
                (id_token is not None and not safe_token(id_token)) or
                token_type != "Bearer" or
                type(expires_in) is not int or not 1 <= expires_in <= 86_400 or
                not isinstance(raw_scope, str) or len(raw_scope) > 4096):
            raise ChatGPTError("OpenAI returned an invalid token response.", code="invalid_token_response")
        scopes = tuple(dict.fromkeys(part for part in raw_scope.split() if part))
        return access_token, refresh_token, id_token or "", expires_in, scopes

    def _post_form(self, endpoint: str, values: dict[str, str]) -> dict:
        body = urllib.parse.urlencode(values).encode("ascii")
        return self._request_json(endpoint, data=body,
                                  headers={"Content-Type": "application/x-www-form-urlencoded",
                                           "Accept": "application/json"})

    def _post_form_empty(self, endpoint: str, values: dict[str, str]) -> None:
        body = urllib.parse.urlencode(values).encode("ascii")
        request = urllib.request.Request(
            endpoint, data=body,
            headers={"Content-Type": "application/x-www-form-urlencoded"}, method="POST"
        )
        try:
            with self._opener.open(request, timeout=self.timeout) as response:
                raw = response.read(65_537)
                if len(raw) > 65_536:
                    raise ChatGPTError("OpenAI revocation response exceeded the size limit.",
                                       code="response_too_large")
        except ChatGPTError:
            raise
        except urllib.error.HTTPError as exc:
            raise self._http_error(exc)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise ChatGPTError("OpenAI session revocation could not be confirmed.",
                               code="revocation_unconfirmed") from None

    def start_sign_in(self, *, profile_id: str | None = None,
                      new_account: bool = False, open_browser: bool = True) -> dict[str, str]:
        """Start OAuth in the user's browser and return a safe attempt status."""
        if profile_id is not None and new_account:
            raise ValueError("choose an existing profile or create a new one")
        with self._pending_lock:
            active = sum(attempt.status in ("pending", "processing") for attempt in self._pending.values())
            if active >= MAX_ACTIVE_SIGN_INS:
                raise ChatGPTError("Too many ChatGPT sign-in attempts are already active.",
                                   code="too_many_sign_ins")
        profile_id = profile_id or str(uuid.uuid4())
        with self.store.locked_state() as saved:
            profiles = saved.setdefault("profiles", {})
            if new_account or profile_id not in profiles:
                if len(profiles) >= MAX_PROFILES:
                    raise ValueError("the local account limit has been reached")
                if not new_account and profile_id is not None and profile_id in profiles:
                    raise ValueError("account profile already exists")
                profiles[profile_id] = {
                    "profile_id": profile_id, "client_id": None, "subject": None,
                    "email": None, "name": None, "status": "pending_registration",
                    "scopes": [], "access_token": None, "refresh_token": None,
                    "id_token": None, "expires_at": 0, "selected_model": None,
                }
            profile = profiles.get(profile_id)
            if not isinstance(profile, dict):
                raise ValueError("account profile unavailable")
            existing = bool(profile.get("client_id"))
            is_new = not existing
            if is_new and not (new_account or profile.get("status") == "pending_registration"):
                raise ValueError("new account registration is required")
            client_id = profile.get("client_id") if existing else CLIENT_PLACEHOLDER
            host_id = saved.get("host_id")
            login_hint = profile.get("email") if existing else None
            id_token_hint = profile.get("id_token") if existing else None
        if not isinstance(host_id, str) or not host_id.startswith("urn:uuid:"):
            raise CredentialStoreError("The stable local host ID is unavailable.")

        callback_server = self._new_callback_server()
        redirect_uri = f"http://127.0.0.1:{callback_server.server_port}/auth/callback"
        verifier, challenge = create_pkce_pair()
        state = secrets.token_urlsafe(32)
        nonce = secrets.token_urlsafe(32)
        attempt_id = secrets.token_urlsafe(24)
        attempt = _Attempt(attempt_id, profile_id, client_id, is_new, redirect_uri,
                           state, nonce, verifier, callback_server)
        handler = callback_server.RequestHandlerClass
        handler.attempt = attempt
        with self._pending_lock:
            self._pending[attempt_id] = attempt
        thread = threading.Thread(target=callback_server.serve_forever,
                                  name="nexus-chatgpt-oauth-callback", daemon=True)
        thread.start()
        url = build_authorization_url(
            client_id=client_id, redirect_uri=redirect_uri, state=state,
            nonce=nonce, code_challenge=challenge, host_id=host_id,
            login_hint=login_hint, id_token_hint=id_token_hint,
            first_registration=is_new,
        )
        if open_browser:
            try:
                self._browser_open(url)
            except Exception:
                # The UI can still render the authorization link for manual open.
                pass
        timer = threading.Timer(self.callback_timeout, self._expire_attempt, args=(attempt_id,))
        timer.daemon = True
        timer.start()
        return {"attempt_id": attempt_id, "authorization_url": url,
                "profile_id": profile_id, "expires_in": str(int(self.callback_timeout))}

    def _new_callback_server(self) -> ThreadingHTTPServer:
        manager = self

        class CallbackHandler(BaseHTTPRequestHandler):
            attempt: _Attempt

            def log_message(self, format: str, *args: object) -> None:
                pass

            def do_GET(self) -> None:
                expected_host = f"127.0.0.1:{self.server.server_port}"
                if (self.client_address[0] not in ("127.0.0.1", "::1") or
                        self.headers.get("Host", "") != expected_host):
                    self._reply(403, "This local authorization callback is not available.")
                    return
                parsed = urllib.parse.urlsplit(self.path)
                if parsed.path != "/auth/callback" or parsed.fragment:
                    self._reply(404, "Authorization callback not found.")
                    return
                try:
                    params = urllib.parse.parse_qs(parsed.query, keep_blank_values=True,
                                                   strict_parsing=True, max_num_fields=20)
                    if any(len(values) != 1 for values in params.values()):
                        raise ValueError("duplicate callback field")
                    manager._complete_callback(self.attempt, {key: values[0] for key, values in params.items()})
                except (ValueError, ChatGPTError, CredentialStoreError) as exc:
                    with self.attempt.lock:
                        if self.attempt.status in ("pending", "processing"):
                            self.attempt.status = "failed"
                            self.attempt.error = (exc.code if isinstance(exc, ChatGPTError) and exc.code
                                                  else "authorization_failed")
                    self._reply(400, "Sign-in could not be completed. Return to NEXUS and try again.")
                    threading.Timer(0.1, self.server.shutdown).start()
                    return
                self._reply(200, "Sign-in result received. You may close this tab and return to NEXUS.")
                threading.Timer(0.1, self.server.shutdown).start()

            def _reply(self, code: int, message: str) -> None:
                body = ("<!doctype html><html><head><meta charset=\"utf-8\"><meta "
                        "name=\"viewport\" content=\"width=device-width\"></head><body>" +
                        "<main><h1>NEXUS</h1><p>" + message + "</p></main></body></html>").encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                try:
                    self.wfile.write(body)
                except OSError:
                    pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), CallbackHandler)
        server.daemon_threads = True
        return server

    def _expire_attempt(self, attempt_id: str) -> None:
        with self._pending_lock:
            attempt = self._pending.pop(attempt_id, None)
        if attempt is not None:
            with attempt.lock:
                if attempt.status == "pending":
                    attempt.status = "expired"
                    attempt.error = "authorization_timeout"
            try:
                with self.store.locked_state() as saved:
                    profile = saved.get("profiles", {}).get(attempt.profile_id)
                    if isinstance(profile, dict) and profile.get("status") == "pending_registration":
                        profile["status"] = "authorization_expired"
            except (CredentialStoreError, OSError):
                pass
            try:
                attempt.callback_server.shutdown()
                attempt.callback_server.server_close()
            except OSError:
                pass

    def _complete_callback(self, attempt: _Attempt, params: dict[str, str]) -> None:
        with attempt.lock:
            if attempt.status != "pending":
                raise ValueError("callback already used")
            received_state = params.get("state", "")
            if not secrets.compare_digest(received_state, attempt.state):
                attempt.status = "failed"
                attempt.error = "state_mismatch"
                raise ValueError("state mismatch")
            oauth_error = params.get("error")
            if oauth_error:
                attempt.status = "denied" if oauth_error == "access_denied" else "failed"
                attempt.error = oauth_error if oauth_error in (
                    "access_denied", "server_error", "temporarily_unavailable", "invalid_request"
                ) else "authorization_failed"
                raise ValueError("authorization was not completed")
            code = params.get("code", "")
            returned_client_id = params.get("client_id")
            if not code or len(code) > 4096:
                attempt.status = "failed"
                attempt.error = "missing_code"
                raise ValueError("authorization code unavailable")
            if attempt.is_new:
                if (not isinstance(returned_client_id, str) or not returned_client_id.strip() or
                        returned_client_id == CLIENT_PLACEHOLDER or
                        len(returned_client_id) > 256):
                    attempt.status = "failed"
                    attempt.error = "missing_registration"
                    raise ValueError("issued client ID unavailable")
                attempt.client_id = returned_client_id
            elif returned_client_id is not None and returned_client_id != attempt.client_id:
                attempt.status = "failed"
                attempt.error = "account_mismatch"
                raise ValueError("unexpected issued client ID")
            attempt.status = "processing"

        # Preserve a successfully issued registration even if the one-time
        # authorization code is expired and a fresh sign-in is needed.
        with self.store.locked_state() as saved:
            profile = saved["profiles"].get(attempt.profile_id)
            if not isinstance(profile, dict):
                raise CredentialStoreError("Pending ChatGPT profile was removed.")
            profile["client_id"] = attempt.client_id
            profile["status"] = "pending_registration"

        token_data = self._post_form(TOKEN_URL, {
            "grant_type": "authorization_code",
            "client_id": attempt.client_id,
            "code": code,
            "code_verifier": attempt.verifier,
            "redirect_uri": attempt.redirect_uri,
            "resource": RESOURCE,
        })
        access_token, refresh_token, id_token, expires_in, scopes = self._valid_token_response(token_data)
        if not id_token:
            raise ChatGPTError("OpenAI did not return a verifiable identity.", code="invalid_id_token")
        identity = self._verify_id_token(id_token, attempt.client_id, nonce=attempt.nonce)
        with self.store.locked_state() as saved:
            profile = saved["profiles"].get(attempt.profile_id)
            if not isinstance(profile, dict):
                raise CredentialStoreError("Pending ChatGPT profile was removed.")
            old_subject = profile.get("subject")
            if old_subject is not None and old_subject != identity["subject"]:
                raise ChatGPTError("The authorized account does not match the selected profile.",
                                   code="account_mismatch")
            profile.update({
                "client_id": attempt.client_id,
                "subject": identity["subject"],
                "email": identity.get("email"),
                "name": identity.get("name"),
                "status": "connected",
                "scopes": list(scopes),
                "access_token": access_token,
                "refresh_token": refresh_token,
                "id_token": id_token,
                "expires_at": int(time.time()) + expires_in,
                "selected_model": profile.get("selected_model"),
                "refresh_pending": None,
            })
            saved["active_profile_id"] = attempt.profile_id
        with attempt.lock:
            attempt.status = "connected"
            attempt.error = None

    def attempt_status(self, attempt_id: str) -> dict[str, str]:
        with self._pending_lock:
            attempt = self._pending.get(attempt_id)
        if attempt is None:
            return {"status": "unknown"}
        with attempt.lock:
            result = {"status": attempt.status, "profile_id": attempt.profile_id}
            if attempt.error:
                result["error"] = attempt.error
            finished = attempt.status not in ("pending", "processing")
        if finished:
            with self._pending_lock:
                if self._pending.get(attempt_id) is attempt:
                    self._pending.pop(attempt_id, None)
        return result

    def _verify_id_token(self, token: str, client_id: str, *, nonce: str | None) -> dict[str, str]:
        try:
            pieces = token.split(".")
            if len(pieces) != 3:
                raise ValueError("malformed JWT")
            header = json.loads(_unb64url(pieces[0], maximum=8192).decode("utf-8"))
            claims = json.loads(_unb64url(pieces[1], maximum=32_768).decode("utf-8"))
            signature = _unb64url(pieces[2], maximum=16_384)
            if (not isinstance(header, dict) or not isinstance(claims, dict) or
                    header.get("crit") is not None or header.get("b64", True) is not True):
                raise ValueError("invalid JWT objects")
            algorithm, kid = header.get("alg"), header.get("kid")
            if algorithm not in ("RS256", "ES256") or not isinstance(kid, str) or len(kid) > 256:
                raise ValueError("unsupported JWT signing key")
            jwks = self._request_json(self._discovery()["jwks_uri"])
            keys = jwks.get("keys")
            if not isinstance(keys, list) or len(keys) > 1000:
                raise ValueError("invalid JWKS")
            matches = [key for key in keys if isinstance(key, dict) and key.get("kid") == kid]
            if len(matches) != 1:
                raise ValueError("unknown signing key")
            key = matches[0]
            key_ops = key.get("key_ops")
            if (key.get("use") not in (None, "sig") or key.get("alg") not in (None, algorithm) or
                    (key_ops is not None and (not isinstance(key_ops, list) or "verify" not in key_ops)) or
                    any(private_part in key for private_part in ("d", "p", "q", "dp", "dq", "qi", "oth"))):
                raise ValueError("wrong signing key use")
            from cryptography.hazmat.primitives import hashes
            from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa, utils
            signed = (pieces[0] + "." + pieces[1]).encode("ascii")
            if algorithm == "RS256":
                if key.get("kty") != "RSA":
                    raise ValueError("wrong key type")
                public_key = rsa.RSAPublicNumbers(
                    int.from_bytes(_unb64url(key.get("e")), "big"),
                    int.from_bytes(_unb64url(key.get("n")), "big"),
                ).public_key()
                if public_key.key_size < 2048:
                    raise ValueError("RSA signing key is too small")
                public_key.verify(signature, signed, padding.PKCS1v15(), hashes.SHA256())
            else:
                if key.get("kty") != "EC" or key.get("crv") != "P-256" or len(signature) != 64:
                    raise ValueError("wrong key type")
                public_key = ec.EllipticCurvePublicNumbers(
                    int.from_bytes(_unb64url(key.get("x")), "big"),
                    int.from_bytes(_unb64url(key.get("y")), "big"),
                    ec.SECP256R1(),
                ).public_key()
                der_signature = utils.encode_dss_signature(
                    int.from_bytes(signature[:32], "big"), int.from_bytes(signature[32:], "big")
                )
                public_key.verify(der_signature, signed, ec.ECDSA(hashes.SHA256()))
            issuer = claims.get("iss")
            audience = claims.get("aud")
            exp = claims.get("exp")
            issued_at = claims.get("iat")
            nbf = claims.get("nbf")
            subject = claims.get("sub")
            now = time.time()
            valid_audience = (isinstance(audience, list) and all(isinstance(item, str) for item in audience) and
                              client_id in audience) if isinstance(audience, list) else audience == client_id
            if (issuer != ISSUER or not valid_audience or type(exp) not in (int, float) or
                    isinstance(exp, bool) or not math.isfinite(exp) or exp < now - 60 or
                    type(issued_at) not in (int, float) or isinstance(issued_at, bool) or
                    not math.isfinite(issued_at) or issued_at > now + 60 or exp <= issued_at or
                    not isinstance(subject, str) or
                    not subject or len(subject) > 512):
                raise ValueError("invalid issuer, audience, expiry, or subject")
            if (nbf is not None and
                    (type(nbf) not in (int, float) or isinstance(nbf, bool) or
                     not math.isfinite(nbf) or nbf > now + 60)):
                raise ValueError("token is not yet valid")
            if isinstance(audience, list) and len(audience) > 1 and claims.get("azp") != client_id:
                raise ValueError("invalid authorized party")
            if claims.get("azp") is not None and claims.get("azp") != client_id:
                raise ValueError("invalid authorized party")
            token_nonce = claims.get("nonce")
            if (nonce is not None and
                    (not isinstance(token_nonce, str) or not secrets.compare_digest(token_nonce, nonce))):
                raise ValueError("nonce mismatch")
            result = {"subject": subject}
            for claim in ("email", "name"):
                value = claims.get(claim)
                if isinstance(value, str) and value.strip() and len(value) <= 512:
                    result[claim] = value.strip()
            return result
        except ChatGPTError:
            raise
        except Exception as exc:
            raise ChatGPTError("OpenAI identity token could not be validated.", code="invalid_id_token") from None

    def accounts(self) -> dict:
        saved = self.store.snapshot()
        accounts = []
        for profile_id, profile in saved.get("profiles", {}).items():
            if not isinstance(profile, dict):
                continue
            # A registration is not an account until the ID token has been
            # verified. Retain incomplete registrations for possible recovery.
            subject = profile.get("subject")
            if not isinstance(subject, str) or not subject.strip():
                continue
            connected = profile.get("status") == "connected" and bool(profile.get("access_token"))
            scopes = profile.get("scopes", [])
            sharing = connected and isinstance(scopes, list) and PLAN_SCOPE in scopes
            accounts.append({
                "profile_id": profile_id,
                "name": profile.get("name"),
                "email": profile.get("email"),
                "connected": connected,
                "plan_authorized": sharing,
                "status": profile.get("status", "disconnected"),
                "expires_at": profile.get("expires_at") if connected else None,
                "selected_model": profile.get("selected_model"),
                "plan_welcome_required": bool(sharing and not profile.get("plan_welcome_seen", False)),
            })
        active = saved.get("active_profile_id")
        return {"accounts": accounts, "active_profile_id": active}

    def select_account(self, profile_id: str) -> dict:
        if not isinstance(profile_id, str) or len(profile_id) > 64:
            raise ValueError("invalid account profile")
        with self.store.locked_state() as saved:
            profile = saved.get("profiles", {}).get(profile_id)
            if not isinstance(profile, dict):
                raise ValueError("account profile is unavailable")
            saved["active_profile_id"] = profile_id
        return self.accounts()

    def active_profile(self) -> dict | None:
        saved = self.store.snapshot()
        profile_id = saved.get("active_profile_id")
        profile = saved.get("profiles", {}).get(profile_id)
        return dict(profile) if isinstance(profile, dict) else None

    def set_selected_model(self, model: str) -> None:
        if not isinstance(model, str) or not model.strip() or len(model) > 256:
            raise ValueError("invalid model identifier")
        with self.store.locked_state() as saved:
            profile_id = saved.get("active_profile_id")
            profile = saved.get("profiles", {}).get(profile_id)
            if not isinstance(profile, dict) or not self._plan_allowed(profile):
                raise ChatGPTError("This account is not authorized for ChatGPT plan usage.",
                                   code="plan_consent_required")
            profile["selected_model"] = model

    def clear_selected_model(self) -> None:
        with self.store.locked_state() as saved:
            profile_id = saved.get("active_profile_id")
            profile = saved.get("profiles", {}).get(profile_id)
            if isinstance(profile, dict):
                profile["selected_model"] = None

    def mark_plan_welcome_seen(self, profile_id: str) -> None:
        with self.store.locked_state() as saved:
            profile = saved.get("profiles", {}).get(profile_id)
            if not isinstance(profile, dict) or not self._plan_allowed(profile):
                raise ValueError("account is not authorized for plan usage")
            profile["plan_welcome_seen"] = True

    def preferred_generation_provider(self) -> str | None:
        value = self.store.snapshot().get("preferred_generation_provider")
        return value if value in ("chatgpt", "openrouter", "ollama") else None

    def set_preferred_generation_provider(self, name: str) -> None:
        if name not in ("chatgpt", "openrouter", "ollama"):
            raise ValueError("invalid generation provider")
        with self.store.locked_state() as saved:
            saved["preferred_generation_provider"] = name

    @staticmethod
    def _plan_allowed(profile: dict) -> bool:
        scopes = profile.get("scopes", [])
        return (profile.get("status") == "connected" and bool(profile.get("access_token")) and
                isinstance(scopes, list) and PLAN_SCOPE in scopes)

    def list_models(self) -> list[dict[str, str]]:
        token = self.access_token()
        response = self._request_json(API_ORIGIN + "/v1/models",
                                      headers={"Authorization": "Bearer " + token,
                                               "Accept": "application/json"})
        models = response.get("models")
        if not isinstance(models, list) or len(models) > MAX_MODELS:
            raise ChatGPTError("OpenAI returned an invalid model catalog.", code="invalid_catalog")
        cleaned = []
        seen = set()
        for item in models:
            if not isinstance(item, dict) or item.get("visibility") != "list":
                continue
            slug, display_name = item.get("slug"), item.get("display_name")
            if (not isinstance(slug, str) or not slug.strip() or len(slug) > 256 or
                    not isinstance(display_name, str) or not display_name.strip() or
                    len(display_name) > 512 or slug in seen):
                raise ChatGPTError("OpenAI returned an invalid model catalog.", code="invalid_catalog")
            seen.add(slug)
            cleaned.append({"id": slug, "name": display_name})
        return cleaned

    def access_token(self, profile_id: str | None = None) -> str:
        profile = self.active_profile() if profile_id is None else self._profile(profile_id)
        if isinstance(profile, dict) and profile.get("status") == "reauth_required":
            raise ChatGPTError("ChatGPT session expired; reconnect this account.", code="reauth_required")
        if not isinstance(profile, dict) or not self._plan_allowed(profile):
            raise ChatGPTError("Sign in and authorize ChatGPT plan usage before inference.",
                               code="plan_consent_required")
        profile_id = profile["profile_id"]
        lock = self._refresh_locks.setdefault(profile_id, threading.RLock())
        with lock:
            needs_finalize = False
            needs_reauth = False
            with self.store.locked_state() as saved:
                current = saved.get("profiles", {}).get(profile_id)
                if isinstance(current, dict) and current.get("status") == "reauth_required":
                    raise ChatGPTError("ChatGPT session expired; reconnect this account.",
                                       code="reauth_required")
                if not isinstance(current, dict) or not self._plan_allowed(current):
                    raise ChatGPTError("This account is not authorized for ChatGPT plan usage.",
                                       code="plan_consent_required")
                if current.get("refresh_pending"):
                    needs_finalize = True
                else:
                    expires_at = current.get("expires_at")
                    if type(expires_at) is not int:
                        raise ChatGPTError("ChatGPT session requires reauthentication.", code="reauth_required")
                    if expires_at - 60 > int(time.time()):
                        return current["access_token"]
                    refresh_token = current.get("refresh_token")
                    if not isinstance(refresh_token, str) or not refresh_token:
                        current.update({"access_token": None, "refresh_token": None,
                                        "id_token": None, "refresh_pending": None,
                                        "scopes": [], "expires_at": 0,
                                        "status": "reauth_required"})
                        needs_reauth = True
                    else:
                        try:
                            token_data = self._post_form(TOKEN_URL, {
                                "grant_type": "refresh_token",
                                "client_id": current["client_id"],
                                "refresh_token": refresh_token,
                                "resource": RESOURCE,
                            })
                        except ChatGPTError as exc:
                            if exc.code in ("invalid_grant", "invalid_refresh_token", "token_expired",
                                            "refresh_token_expired", "refresh_token_invalidated",
                                            "refresh_token_reused"):
                                current.update({"access_token": None, "refresh_token": None,
                                                "id_token": None, "refresh_pending": None,
                                                "scopes": [], "expires_at": 0,
                                                "status": "reauth_required"})
                                needs_reauth = True
                            else:
                                raise
                        if not needs_reauth:
                            access, replacement, id_token, expires_in, scopes = self._valid_token_response(token_data)
                            if replacement is None:
                                raise ChatGPTError("OpenAI did not rotate the refresh token.", code="invalid_token_response")
                            current["refresh_pending"] = {
                                "access_token": access,
                                "refresh_token": replacement,
                                "id_token": id_token or None,
                                "expires_in": expires_in,
                                "scopes": list(scopes) if scopes else current.get("scopes", []),
                            }
                            needs_finalize = True
            if needs_reauth:
                raise ChatGPTError("ChatGPT session expired; reconnect this account.", code="reauth_required")
            # The rotated refresh token is committed before validating a new
            # ID token. If JWKS is temporarily unavailable, the pending state
            # survives restart and the consumed token is never reused.
            if needs_finalize:
                permission_lost = False
                with self.store.locked_state() as saved:
                    current = saved.get("profiles", {}).get(profile_id)
                    if not isinstance(current, dict):
                        raise ChatGPTError("ChatGPT account is unavailable.", code="reauth_required")
                    self._finish_pending_refresh(current)
                    permission_lost = not self._plan_allowed(current)
                    refreshed_access = current.get("access_token")
                if permission_lost:
                    raise ChatGPTError("ChatGPT plan usage is no longer authorized for this account.",
                                       code="plan_consent_required")
                if not isinstance(refreshed_access, str):
                    raise ChatGPTError("ChatGPT session requires reauthentication.", code="reauth_required")
                return refreshed_access

    def _finish_pending_refresh(self, profile: dict) -> None:
        pending = profile.get("refresh_pending")
        if not isinstance(pending, dict):
            return
        new_id_token = pending.get("id_token")
        if new_id_token:
            identity = self._verify_id_token(new_id_token, profile["client_id"], nonce=None)
            if identity["subject"] != profile.get("subject"):
                raise ChatGPTError("Refreshed identity did not match the selected account.",
                                   code="account_mismatch")
            profile["id_token"] = new_id_token
            if identity.get("email"):
                profile["email"] = identity["email"]
            if identity.get("name"):
                profile["name"] = identity["name"]
        scopes = pending.get("scopes")
        profile["scopes"] = scopes if isinstance(scopes, list) else profile.get("scopes", [])
        profile["access_token"] = pending["access_token"]
        profile["refresh_token"] = pending["refresh_token"]
        profile["expires_at"] = int(time.time()) + pending["expires_in"]
        profile["status"] = "connected"
        profile["refresh_pending"] = None

    def _profile(self, profile_id: str) -> dict | None:
        if not isinstance(profile_id, str) or len(profile_id) > 64:
            return None
        profile = self.store.snapshot().get("profiles", {}).get(profile_id)
        return dict(profile) if isinstance(profile, dict) else None

    def disconnect(self, profile_id: str | None = None) -> bool:
        """Revoke remotely if possible, then always clear local bearer tokens."""
        confirmed = False
        with self.store.locked_state() as current:
            target = profile_id or current.get("active_profile_id")
            profile = current.get("profiles", {}).get(target)
            if not isinstance(profile, dict):
                raise ValueError("account profile unavailable")
            refresh_token = profile.get("refresh_token")
            if isinstance(refresh_token, str) and refresh_token:
                try:
                    endpoint = self._discovery()["revocation_endpoint"]
                    self._post_form_empty(endpoint, {
                        "token": refresh_token,
                        "token_type_hint": "refresh_token",
                        "client_id": profile["client_id"],
                    })
                    confirmed = True
                except ChatGPTError:
                    confirmed = False
            profile.update({"access_token": None, "refresh_token": None, "id_token": None,
                            "refresh_pending": None, "scopes": [], "expires_at": 0,
                            "status": "disconnected", "selected_model": None})
            if current.get("active_profile_id") == target:
                current["active_profile_id"] = None
        return confirmed

    def close(self) -> None:
        """Stop pending loopback callback listeners without revoking accounts."""
        with self._pending_lock:
            attempts = list(self._pending.values())
            self._pending.clear()
        for attempt in attempts:
            with attempt.lock:
                if attempt.status == "pending":
                    attempt.status = "cancelled"
            try:
                attempt.callback_server.shutdown()
                attempt.callback_server.server_close()
            except OSError:
                pass

