import io
import json
import unittest
from threading import Event
from unittest.mock import patch
from urllib.error import URLError

from nexus.ai.ollama import OllamaError, OllamaProvider


class Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


class OllamaTests(unittest.TestCase):
    def setUp(self):
        self.client = OllamaProvider(chat_model="chat-local", embedding_model="embedding-local", timeout=5)

    def call_with_response(self, response, callback):
        captured = []
        def opening(request, timeout):
            captured.append((request, timeout))
            return Response(json.dumps(response).encode())
        with patch.object(self.client._opener, "open", side_effect=opening):
            result = callback()
        return result, captured[0]

    def test_embedding_request_and_batch_validation(self):
        result, (request, timeout) = self.call_with_response({"embeddings": [[0.1, 0.2], [0.4, 0.6]]},
                                                             lambda: self.client.embed(["alpha", "beta"]))
        self.assertEqual(result, [[0.1, 0.2], [0.4, 0.6]])
        self.assertEqual(timeout, 5)
        self.assertEqual(request.full_url, "http://127.0.0.1:11434/api/embed")
        self.assertEqual(json.loads(request.data), {"model": "embedding-local", "input": ["alpha", "beta"], "truncate": False})
        for invalid in ({"embeddings": [[1], [1, 2]]}, {"embeddings": [[float("nan")], [1]]},
                        {"embeddings": [[True], [1]]}, {"embeddings": [[1]]}):
            with self.assertRaises(OllamaError):
                self.call_with_response(invalid, lambda: self.client.embed(["a", "b"]))

    def test_chat_request_and_schema(self):
        schema = {"type": "object", "properties": {}}
        result, (request, _) = self.call_with_response({"done": True, "message": {"content": '{"ok":true}'}},
            lambda: self.client.chat([{"role": "user", "content": "Oi"}], json_schema=schema))
        self.assertEqual(result, '{"ok":true}')
        payload = json.loads(request.data)
        self.assertEqual(payload["format"], schema)
        self.assertFalse(payload["stream"])
        self.assertEqual(payload["options"]["num_predict"], 512)
        with self.assertRaises(OllamaError):
            self.call_with_response({"done": False, "message": {"content": "unfinished"}},
                                    lambda: self.client.chat([{"role": "user", "content": "hi"}]))

    def test_fail_closed_for_invalid_inputs_and_remote_origin(self):
        for url in ("http://example.com:11434", "http://127.0.0.1@evil.test", "http://localhost/api", "https://localhost", "http://127.0.0.1:0"):
            with self.assertRaises(ValueError):
                OllamaProvider(url, chat_model="a", embedding_model="b")
        for messages in ([], [{"role": "tool", "content": "x"}], [{"role": "user", "content": 1}]):
            with self.assertRaises(ValueError):
                self.client.chat(messages)
        with self.assertRaises(ValueError):
            self.client.embed([])

    def test_errors_do_not_echo_private_request_or_server_message(self):
        with patch.object(self.client._opener, "open", side_effect=URLError("server secret")):
            with self.assertRaises(OllamaError) as caught:
                self.client.embed(["private content"])
        self.assertNotIn("private", str(caught.exception))
        self.assertNotIn("secret", str(caught.exception))
        self.assertIsNone(caught.exception.__cause__)

    def test_response_size_limit(self):
        with patch("nexus.ai.ollama.MAX_RESPONSE_BYTES", 5), patch.object(self.client._opener, "open", return_value=Response(b"123456")):
            with self.assertRaisesRegex(OllamaError, "size limit"):
                self.client.embed(["x"])

    def test_stream_returns_actual_ndjson_deltas_and_closes(self):
        raw = (b'{"done":false,"message":{"content":"Ol"}}\n'
               b'{"done":false,"message":{"content":"a"}}\n'
               b'{"done":true,"done_reason":"stop","message":{"content":"!"}}\n')
        response = Response(raw)
        with patch.object(self.client._opener, "open", return_value=response) as opening:
            self.assertEqual(list(self.client.stream_chat([{"role":"user","content":"oi"}])), ["Ol", "a", "!"])
        self.assertTrue(response.closed)
        self.assertTrue(json.loads(opening.call_args.args[0].data)["stream"])

    def test_stream_cancel_closes_and_incomplete_fails(self):
        event = Event()
        response = Response(b'{"done":false,"message":{"content":"part"}}\n'
                            b'{"done":true,"message":{"content":"end"}}\n')
        with patch.object(self.client._opener, "open", return_value=response):
            stream = self.client.stream_chat([{"role":"user","content":"oi"}], cancel=event)
            self.assertEqual(next(stream), "part")
            event.set()
            self.assertEqual(list(stream), [])
        self.assertTrue(response.closed)
        with patch.object(self.client._opener, "open", return_value=Response(b'{"done":false,"message":{"content":"x"}}\n')):
            with self.assertRaisesRegex(OllamaError, "incomplete"):
                list(self.client.stream_chat([{"role":"user","content":"oi"}]))


if __name__ == "__main__":
    unittest.main()
