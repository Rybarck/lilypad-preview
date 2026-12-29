"""Offline tests of HTTP protocol and failure handling; no live model called."""
import io
import json
import unittest
import urllib.error
from threading import Event

from nexus.ai.openrouter import OpenRouterError, OpenRouterProvider


class FakeResponse(io.BytesIO):
    pass


class FakeOpener:
    def __init__(self, response):
        self.response = response
        self.requests = []

    def open(self, request, timeout):
        self.requests.append(request)
        if isinstance(self.response, Exception):
            raise self.response
        return FakeResponse(json.dumps(self.response).encode())


class OpenRouterTests(unittest.TestCase):
    def setUp(self):
        self.provider = OpenRouterProvider(api_key="test-secret", chat_model="vendor/chat",
                                           embedding_model="vendor/embed")

    def fake(self, value):
        opener = FakeOpener(value)
        self.provider._opener = opener
        return opener

    def test_chat_schema_and_bearer(self):
        opener = self.fake({"choices": [{"finish_reason": "stop", "message": {"content": "{}"}}]})
        self.assertEqual(self.provider.chat([{"role": "user", "content": "Hi"}], json_schema={"type": "object"}), "{}")
        request = opener.requests[0]
        body = json.loads(request.data)
        self.assertEqual(request.full_url, "https://openrouter.ai/api/v1/chat/completions")
        self.assertEqual(request.get_header("Authorization"), "Bearer test-secret")
        self.assertEqual(body["response_format"]["type"], "json_schema")
        self.assertTrue(body["provider"]["require_parameters"])
        self.assertFalse(body["stream"])
        self.assertNotIn("test-secret", repr(self.provider))

    def test_embeddings_are_sorted_by_index(self):
        opener = self.fake({"data": [{"index": 1, "embedding": [0.0, 1.0]},
                                    {"index": 0, "embedding": [1.0, 0.0]}]})
        self.assertEqual(self.provider.embed(["a", "b"]), [[1.0, 0.0], [0.0, 1.0]])
        self.assertEqual(opener.requests[0].full_url, "https://openrouter.ai/api/v1/embeddings")

    def test_bad_embeddings_fail_closed(self):
        for data in ([{"index": 0, "embedding": [1]}, {"index": 0, "embedding": [2]}],
                     [{"index": 0, "embedding": [1]}, {"index": 1, "embedding": [True]}],
                     [{"index": 0, "embedding": [1]}, {"index": 1, "embedding": [1, 2]}]):
            self.fake({"data": data})
            with self.assertRaises(OpenRouterError):
                self.provider.embed(["a", "b"])

    def test_failure_does_not_expose_remote_error_body_or_key(self):
        error = urllib.error.HTTPError("https://openrouter.ai", 401, "test-secret", {}, io.BytesIO(b"test-secret"))
        self.fake(error)
        with self.assertRaises(OpenRouterError) as caught:
            self.provider.list_models()
        self.assertNotIn("test-secret", str(caught.exception))
        self.assertIsNone(caught.exception.__cause__)

    def test_incomplete_chat_and_invalid_key_are_rejected(self):
        self.fake({"choices": [{"finish_reason": "length", "message": {"content": "{}"}}]})
        with self.assertRaises(OpenRouterError):
            self.provider.chat([{"role": "user", "content": "Hi"}])
        for key in ("", "key\nheader", "key with space", "é"):
            with self.assertRaises(ValueError):
                OpenRouterProvider(api_key=key)

    def test_catalogs_and_missing_models(self):
        provider = OpenRouterProvider(api_key="test-secret")
        provider._opener = FakeOpener({"data": [{"id": "a/b", "name": "A B"}]})
        self.assertEqual(provider.list_models(), [{"id": "a/b", "name": "A B"}])
        self.assertEqual(provider.list_embedding_models(), [{"id": "a/b", "name": "A B"}])
        self.assertEqual(provider._opener.requests[-1].full_url, "https://openrouter.ai/api/v1/embeddings/models")
        with self.assertRaises(ValueError):
            provider.embed(["a"])
        with self.assertRaises(ValueError):
            provider.chat([{"role": "user", "content": "Hi"}])
        replacement = provider.with_models(chat_model="v/chat", embedding_model="v/embed")
        self.assertEqual((replacement.chat_model, replacement.embedding_model), ("v/chat", "v/embed"))
        self.assertNotIn("test-secret", repr(replacement))

    def test_invalid_catalog_rejected(self):
        self.fake({"data": [{"id": "a", "name": "A"}, {"id": "a", "name": "A"}]})
        with self.assertRaises(OpenRouterError):
            self.provider.list_models()

    def test_stream_yields_real_sse_deltas_and_rejects_truncation(self):
        class StreamOpener:
            def __init__(self, body):
                self.body = body
                self.request = None
            def open(self, request, timeout):
                self.request = request
                return FakeResponse(self.body)
        opener = StreamOpener(b': keepalive\n\ndata: {"choices":[{"delta":{"content":"Ol"},"finish_reason":null}]}\n\n'
                              b'data: {"choices":[{"delta":{"content":"a"},"finish_reason":null}]}\n\n'
                              b'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\n'
                              b'data: [DONE]\n\n')
        self.provider._opener = opener
        self.assertEqual(list(self.provider.stream_chat([{"role": "user", "content": "Oi"}])), ["Ol", "a"])
        self.assertTrue(json.loads(opener.request.data)["stream"])
        self.provider._opener = StreamOpener(b'data: {"choices":[{"delta":{"content":"x"},"finish_reason":null}]}\n\n')
        with self.assertRaises(OpenRouterError):
            list(self.provider.stream_chat([{"role": "user", "content": "Oi"}]))
        self.provider._opener = StreamOpener(b'data: {"choices":[{"delta":{"content":"x"},"finish_reason":null}]}\n\ndata: [DONE]\n\n')
        with self.assertRaises(OpenRouterError):
            list(self.provider.stream_chat([{"role": "user", "content": "Oi"}]))

    def test_stream_cancellation_stops_before_next_delta(self):
        cancel = Event()
        class StreamOpener:
            def open(self, request, timeout):
                return FakeResponse(b'data: {"choices":[{"delta":{"content":"one"},"finish_reason":null}]}\n\n'
                                    b'data: {"choices":[{"delta":{"content":"two"},"finish_reason":null}]}\n\n')
        self.provider._opener = StreamOpener()
        stream = self.provider.stream_chat([{"role": "user", "content": "Hi"}], cancel=cancel)
        self.assertEqual(next(stream), "one")
        cancel.set()
        self.assertEqual(list(stream), [])


if __name__ == "__main__":
    unittest.main()
