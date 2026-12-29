from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
import hashlib
import io
import json
import base64
import tempfile
import threading
import time
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import urlopen

from nexus.ai.chatgpt import ChatGPTProvider
from nexus.ai.chatgpt_oauth import (
    API_ORIGIN,
    AUTH_ORIGIN,
    PLAN_SCOPE,
    SCOPES,
    ChatGPTAuthManager,
    ChatGPTError,
    build_authorization_url,
    create_pkce_pair,
)
from nexus.ai.chatgpt_storage import ChatGPTCredentialStore
from nexus.studio.server import Handler, StudioServer


class MemoryStore:
    def __init__(self, initial: dict | None = None):
        self.data = initial or {
            "version": 1,
            "host_id": "urn:uuid:11111111-1111-4111-8111-111111111111",
            "active_profile_id": None,
            "profiles": {},
        }
        self.lock = threading.RLock()

    @contextmanager
    def locked_state(self):
        with self.lock:
            yield self.data

    def snapshot(self):
        with self.lock:
            return deepcopy(self.data)


class _Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


class ChatGPTIntegrationTests(unittest.TestCase):
    def test_accounts_hide_incomplete_registrations_without_removing_them(self):
        store = MemoryStore({
            "version": 1,
            "host_id": "urn:uuid:11111111-1111-4111-8111-111111111111",
            "active_profile_id": "connected",
            "profiles": {
                "connected": {"subject": "user-a", "status": "connected",
                              "access_token": "access", "scopes": [PLAN_SCOPE]},
                "no_consent": {"subject": "user-b", "status": "connected",
                               "access_token": "access", "scopes": []},
                "disconnected": {"subject": "user-c", "status": "disconnected"},
                "failed": {"subject": None, "client_id": "issued-client",
                           "status": "pending_registration"},
                "expired": {"subject": None, "client_id": None,
                            "status": "authorization_expired"},
            },
        })
        manager = ChatGPTAuthManager(store)
        accounts = manager.accounts()
        self.assertEqual([a["profile_id"] for a in accounts["accounts"]],
                         ["connected", "no_consent", "disconnected"])
        self.assertEqual(accounts["active_profile_id"], "connected")
        self.assertFalse(accounts["accounts"][1]["plan_authorized"])
        self.assertEqual(store.snapshot()["profiles"]["failed"]["client_id"], "issued-client")

    def test_pkce_and_authorization_url_use_documented_scopes(self):
        verifier, challenge = create_pkce_pair()
        expected = base64.urlsafe_b64encode(
            hashlib.sha256(verifier.encode("ascii")).digest()
        ).rstrip(b"=").decode("ascii")
        self.assertEqual(challenge, expected)
        self.assertGreaterEqual(len(verifier), 43)

        url = build_authorization_url(
            client_id="dynamic_agent_client",
            redirect_uri="http://127.0.0.1:43210/auth/callback",
            state="state-value",
            nonce="nonce-value",
            code_challenge=challenge,
            host_id="urn:uuid:11111111-1111-4111-8111-111111111111",
            first_registration=True,
        )
        query = parse_qs(urlsplit(url).query)
        self.assertEqual(urlsplit(url).scheme + "://" + urlsplit(url).netloc + urlsplit(url).path,
                         AUTH_ORIGIN + "/api/accounts/authorize")
        self.assertEqual(query["code_challenge_method"], ["S256"])
        self.assertEqual(query["code_challenge"], [challenge])
        self.assertEqual(set(query["scope"][0].split()), set(SCOPES))
        self.assertEqual(query["resource"], ["https://api.openai.com/v1"])
        self.assertEqual(query["agent_name_hint"], ["NEXUS"])

    def test_loopback_callback_exchanges_code_and_keeps_auth_separate_from_plan_scope(self):
        manager = ChatGPTAuthManager(MemoryStore(), callback_timeout=30)
        exchanged = []

        def token_exchange(endpoint, values):
            exchanged.append((endpoint, dict(values)))
            return {
                "access_token": "access-value",
                "refresh_token": "refresh-value",
                "id_token": "signed-id-token",
                "token_type": "Bearer",
                "expires_in": 3600,
                "scope": "openid profile email offline_access resource.invoke",
            }

        manager._post_form = token_exchange
        manager._verify_id_token = lambda token, client_id, *, nonce: {
            "subject": "subject-1", "email": "nexus@example.test", "name": "Nexus User"
        }
        try:
            result = manager.start_sign_in(new_account=True, open_browser=False)
            auth_query = parse_qs(urlsplit(result["authorization_url"]).query)
            callback = manager._pending[result["attempt_id"]]
            callback_query = {
                "code": "one-time-code",
                "state": auth_query["state"][0],
                "client_id": "issued-public-client-id",
            }
            callback_url = callback.redirect_uri + "?" + urlencode(callback_query)
            with urlopen(callback_url, timeout=5) as response:
                self.assertEqual(response.status, 200)
                response.read()

            account = manager.accounts()
            self.assertEqual(account["active_profile_id"], result["profile_id"])
            self.assertTrue(account["accounts"][0]["connected"])
            self.assertFalse(account["accounts"][0]["plan_authorized"])
            self.assertEqual(exchanged[0][1]["code_verifier"], callback.verifier)
            self.assertEqual(exchanged[0][1]["client_id"], "issued-public-client-id")
            with self.assertRaises(ChatGPTError) as unauthorized:
                manager.access_token(result["profile_id"])
            self.assertEqual(unauthorized.exception.code, "plan_consent_required")
        finally:
            manager.close()

    def test_state_mismatch_fails_before_token_exchange(self):
        manager = ChatGPTAuthManager(MemoryStore(), callback_timeout=30)
        exchanges = []
        manager._post_form = lambda *args, **kwargs: exchanges.append((args, kwargs))
        try:
            result = manager.start_sign_in(new_account=True, open_browser=False)
            attempt = manager._pending[result["attempt_id"]]
            with self.assertRaises(ValueError):
                manager._complete_callback(attempt, {
                    "code": "one-time-code", "state": "wrong-state",
                    "client_id": "issued-public-client-id",
                })
            self.assertEqual(attempt.error, "state_mismatch")
            self.assertEqual(exchanges, [])
        finally:
            manager.close()

    def test_attempt_status_returns_objects_while_oauth_is_pending_or_processing(self):
        manager = ChatGPTAuthManager(MemoryStore(), callback_timeout=30)
        try:
            result = manager.start_sign_in(new_account=True, open_browser=False)
            attempt = manager._pending[result["attempt_id"]]
            self.assertEqual(manager.attempt_status(result["attempt_id"])["status"], "pending")
            with attempt.lock:
                attempt.status = "processing"
            self.assertEqual(manager.attempt_status(result["attempt_id"])["status"], "processing")
            with attempt.lock:
                attempt.status = "connected"
            self.assertEqual(manager.attempt_status(result["attempt_id"])["status"], "connected")
            self.assertEqual(manager.attempt_status(result["attempt_id"])["status"], "unknown")
        finally:
            manager.close()

    def test_refresh_rotates_tokens_and_is_account_specific(self):
        now = __import__("time").time()
        store = MemoryStore({
            "version": 1,
            "host_id": "urn:uuid:11111111-1111-4111-8111-111111111111",
            "active_profile_id": "account-a",
            "profiles": {
                "account-a": {"profile_id": "account-a", "client_id": "client-a", "subject": "a",
                              "status": "connected", "scopes": [PLAN_SCOPE], "access_token": "old-a",
                              "refresh_token": "refresh-a", "id_token": None,
                              "expires_at": int(now) - 10, "selected_model": "model-a"},
                "account-b": {"profile_id": "account-b", "client_id": "client-b", "subject": "b",
                              "status": "connected", "scopes": [PLAN_SCOPE], "access_token": "access-b",
                              "refresh_token": "refresh-b", "id_token": None,
                              "expires_at": int(now) + 3600, "selected_model": "model-b"},
            },
        })
        manager = ChatGPTAuthManager(store)
        calls = []

        def refresh(endpoint, values):
            calls.append(dict(values))
            return {"access_token": "new-access-a", "refresh_token": "new-refresh-a",
                    "token_type": "Bearer", "expires_in": 3600, "scope": PLAN_SCOPE}

        manager._post_form = refresh
        self.assertEqual(manager.access_token("account-a"), "new-access-a")
        self.assertEqual(manager.access_token("account-b"), "access-b")
        self.assertEqual(calls[0]["refresh_token"], "refresh-a")
        profile = store.snapshot()["profiles"]["account-a"]
        self.assertEqual(profile["refresh_token"], "new-refresh-a")
        self.assertIsNone(profile["refresh_pending"])

    def test_disconnect_revokes_when_possible_and_clears_local_tokens(self):
        store = MemoryStore({
            "version": 1,
            "host_id": "urn:uuid:11111111-1111-4111-8111-111111111111",
            "active_profile_id": "account-a",
            "profiles": {"account-a": {"profile_id": "account-a", "client_id": "client-a",
                                        "subject": "subject-a", "email": "user@example.test",
                                        "status": "connected", "scopes": [PLAN_SCOPE],
                                        "access_token": "access-a", "refresh_token": "refresh-a",
                                        "id_token": "id-a", "expires_at": 12345,
                                        "selected_model": "model-a"}},
        })
        manager = ChatGPTAuthManager(store)
        manager._discovery = lambda: {"revocation_endpoint": AUTH_ORIGIN + "/oauth/revoke"}
        revoked = []
        manager._post_form_empty = lambda endpoint, values: revoked.append((endpoint, dict(values)))
        self.assertTrue(manager.disconnect())
        profile = store.snapshot()["profiles"]["account-a"]
        self.assertIsNone(profile["access_token"])
        self.assertIsNone(profile["refresh_token"])
        self.assertEqual(profile["status"], "disconnected")
        self.assertIsNone(store.snapshot()["active_profile_id"])
        self.assertEqual(revoked[0][1]["token_type_hint"], "refresh_token")

    def test_model_discovery_filters_private_models_and_uses_account_bearer(self):
        manager = ChatGPTAuthManager(MemoryStore())
        manager.access_token = lambda profile_id=None: "account-access-token"
        captured = {}

        class Opener:
            def open(self, request, timeout):
                captured["url"] = request.full_url
                captured["authorization"] = request.get_header("Authorization")
                return _Response(json.dumps({"models": [
                    {"slug": "public-model", "display_name": "Public Model", "visibility": "list"},
                    {"slug": "private-model", "display_name": "Private", "visibility": "hide"},
                ]}).encode())

        manager._opener = Opener()
        self.assertEqual(manager.list_models(), [{"id": "public-model", "name": "Public Model"}])
        self.assertEqual(captured["url"], API_ORIGIN + "/v1/models")
        self.assertEqual(captured["authorization"], "Bearer account-access-token")

    def test_responses_request_streaming_structured_payload_and_usage(self):
        profile = {"profile_id": "account-a", "selected_model": "selected-slug"}

        class Auth:
            def active_profile(self):
                return dict(profile)

            def access_token(self, profile_id=None):
                self.profile_id = profile_id
                return "oauth-access-token"

        auth = Auth()
        events = (
            b'event: response.output_text.delta\n'
            b'data: {"type":"response.output_text.delta","delta":"Hello"}\n\n'
            b'event: response.completed\n'
            b'data: {"type":"response.completed","response":{"usage":{"input_tokens":7,"output_tokens":2}}}\n\n'
        )
        captured = {}

        class Opener:
            def open(self, request, timeout):
                captured["headers"] = dict(request.header_items())
                captured["payload"] = json.loads(request.data)
                return _Response(events)

        provider = ChatGPTProvider(auth, timeout=4)
        provider._opener = Opener()
        result = provider.chat([
            {"role": "system", "content": "Use only supplied evidence."},
            {"role": "user", "content": "Hello?"},
        ], json_schema={"type": "object", "properties": {"answer": {"type": "string"}}})
        self.assertEqual(result, "Hello")
        self.assertEqual(auth.profile_id, "account-a")
        self.assertEqual(captured["headers"]["Authorization"], "Bearer oauth-access-token")
        self.assertEqual(captured["payload"]["model"], "selected-slug")
        self.assertFalse(captured["payload"]["store"])
        self.assertTrue(captured["payload"]["stream"])
        self.assertEqual(captured["payload"]["instructions"], "Use only supplied evidence.")
        self.assertEqual(captured["payload"]["text"]["format"]["type"], "json_schema")
        self.assertEqual(provider.last_usage, {"input_tokens": 7, "output_tokens": 2})

    def test_embeddings_are_delegated_and_never_use_chatgpt_billing(self):
        class Auth:
            def access_token(self, profile_id=None):
                raise AssertionError("embedding must not request a ChatGPT access token")

        class Embeddings:
            embedding_model = "local-embedder"

            def embed(self, texts):
                return [[float(len(text))] for text in texts]

        provider = ChatGPTProvider(Auth(), embedding_provider=Embeddings())
        self.assertEqual(provider.embed(["one", "two"]), [[3.0], [3.0]])
        self.assertEqual(provider.embedding_model, "local-embedder")
        with self.assertRaises(ChatGPTError) as missing:
            ChatGPTProvider(Auth()).embed(["text"])
        self.assertEqual(missing.exception.code, "embedding_provider_required")

    def test_studio_restores_chatgpt_only_when_it_is_the_saved_provider(self):
        profile = {"profile_id": "account-a", "client_id": "client-a", "subject": "subject-a",
                   "status": "connected", "scopes": [PLAN_SCOPE], "access_token": "access-a",
                   "refresh_token": "refresh-a", "expires_at": int(time.time()) + 3600,
                   "selected_model": "model-a"}
        store = MemoryStore({
            "version": 1,
            "host_id": "urn:uuid:11111111-1111-4111-8111-111111111111",
            "active_profile_id": "account-a",
            "profiles": {"account-a": profile},
        })
        manager = ChatGPTAuthManager(store)
        server = StudioServer(0, chatgpt_manager=manager)
        try:
            self.assertEqual(server.ai_provider_name, "chatgpt")
            self.assertTrue(server.ai_ready())
        finally:
            server.server_close()

        manager.set_preferred_generation_provider("openrouter")
        server = StudioServer(0, chatgpt_manager=manager)
        try:
            self.assertIsNone(server.ai_provider_name)
            self.assertFalse(server.ai_ready())
        finally:
            server.server_close()

    def test_subscription_errors_are_distinguished_without_fallback(self):
        limited = Handler._conversation_error_message(ChatGPTError(
            "rate limited", code="subscription_sharing_usage_limit_exceeded", status_code=429))
        unavailable = Handler._conversation_error_message(ChatGPTError(
            "usage unavailable", code="subscription_sharing_usage_unavailable", status_code=503))
        ineligible = Handler._conversation_error_message(ChatGPTError(
            "not eligible", code="subscription_sharing_user_not_eligible", status_code=403))
        self.assertIn("limite de uso", limited)
        self.assertIn("preservados", unavailable)
        self.assertIn("não está elegível", ineligible)

    def test_incomplete_or_failed_stream_is_not_reported_as_success(self):
        class Auth:
            def access_token(self, profile_id=None):
                return "unused"

        provider = ChatGPTProvider(Auth())
        with self.assertRaises(ChatGPTError):
            provider._event_content("response.failed", [
                b'{"type":"response.failed","response":{"error":{"code":"response_failed"}}}'
            ])
        with self.assertRaises(ChatGPTError) as raised:
            provider._event_content("response.incomplete", [
                b'{"type":"response.incomplete","response":{"incomplete_details":{"reason":"max_output_tokens"}}}'
            ])
        self.assertEqual(raised.exception.code, "max_output_tokens")
        with self.assertRaises(ValueError):
            provider._payload([{"role": "system", "content": "Only instructions"}], json_schema=None)
        with self.assertRaises(ValueError):
            provider._payload([{"role": "user", "content": "x" * 250_001}], json_schema=None)

    def test_id_token_signature_claims_and_nonce_are_verified(self):
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import padding, rsa

        def b64url(data: bytes) -> str:
            return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")

        private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        public = private.public_key().public_numbers()
        jwk = {"kty": "RSA", "kid": "test-key", "use": "sig", "alg": "RS256",
               "n": b64url(public.n.to_bytes((public.n.bit_length() + 7) // 8, "big")),
               "e": b64url(public.e.to_bytes((public.e.bit_length() + 7) // 8, "big"))}

        class Opener:
            def open(self, request, timeout):
                return _Response(json.dumps({"keys": [jwk]}).encode())

        manager = ChatGPTAuthManager(MemoryStore())
        manager._discovery_cache = {"jwks_uri": AUTH_ORIGIN + "/.well-known/jwks.json"}
        manager._opener = Opener()

        def token_for(nonce: str, *, exp: int | float | None = None) -> str:
            now = time.time()
            header = {"alg": "RS256", "kid": "test-key"}
            claims = {"iss": AUTH_ORIGIN, "aud": "client-id", "sub": "subject-1",
                      "exp": exp if exp is not None else now + 3600, "iat": now,
                      "nonce": nonce, "email": "nexus@example.test"}
            encoded_header = b64url(json.dumps(header, separators=(",", ":")).encode())
            encoded_claims = b64url(json.dumps(claims, separators=(",", ":")).encode())
            signed = f"{encoded_header}.{encoded_claims}".encode("ascii")
            signature = private.sign(signed, padding.PKCS1v15(), hashes.SHA256())
            return f"{encoded_header}.{encoded_claims}.{b64url(signature)}"

        identity = manager._verify_id_token(token_for("nonce-1"), "client-id", nonce="nonce-1")
        self.assertEqual(identity["subject"], "subject-1")
        with self.assertRaises(ChatGPTError):
            manager._verify_id_token(token_for("other-nonce"), "client-id", nonce="nonce-1")
        with self.assertRaises(ChatGPTError):
            manager._verify_id_token(token_for("nonce-1", exp=float("nan")), "client-id", nonce="nonce-1")

    def test_credentials_are_encrypted_at_rest(self):
        class Backend:
            priority = 1

        class Keyring:
            def __init__(self):
                self.values = {}

            def get_keyring(self):
                return Backend()

            def get_password(self, service, account):
                return self.values.get((service, account))

            def set_password(self, service, account, value):
                self.values[(service, account)] = value

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "credentials.sqlite3"
            store = ChatGPTCredentialStore(path, keyring_module=Keyring())
            with store.locked_state() as state:
                state["profiles"]["p1"] = {"access_token": "must-not-be-plaintext"}
            self.assertEqual(store.snapshot()["profiles"]["p1"]["access_token"], "must-not-be-plaintext")
            self.assertNotIn(b"must-not-be-plaintext", path.read_bytes())


if __name__ == "__main__":
    unittest.main()
