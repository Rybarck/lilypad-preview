"""Opt-in local audit of app-server's outgoing tool declarations; no credentials.

Starts a loopback fake Responses endpoint and returns a synthetic text stream.
This does not establish tool-dispatch safety or cover other Codex versions.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
from http.server import BaseHTTPRequestHandler, HTTPServer
from queue import Empty, Queue

from nexus.ai.codex_legacy import find_codex


def main() -> None:
    executable = find_codex()
    if not executable:
        raise SystemExit("Codex not found")
    captured: Queue = Queue()

    class Receiver(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            length = min(int(self.headers.get("Content-Length", "0")), 2_000_000)
            body = json.loads(self.rfile.read(length))
            captured.put(body)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Connection", "close")
            self.end_headers()
            item = {"id": "msg_probe", "type": "message", "role": "assistant", "status": "completed",
                    "content": [{"type": "output_text", "text": "probe", "annotations": []}]}
            response = {"id": "resp_probe", "object": "response", "status": "completed",
                        "output": [item], "usage": {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2}}
            events = [
                {"type": "response.created", "response": {"id": "resp_probe", "status": "in_progress", "output": []}},
                {"type": "response.output_item.added", "output_index": 0, "item": {"id": "msg_probe", "type": "message", "role": "assistant", "status": "in_progress", "content": []}},
                {"type": "response.content_part.added", "item_id": "msg_probe", "output_index": 0, "content_index": 0, "part": {"type": "output_text", "text": "", "annotations": []}},
                {"type": "response.output_text.delta", "item_id": "msg_probe", "output_index": 0, "content_index": 0, "delta": "probe"},
                {"type": "response.output_text.done", "item_id": "msg_probe", "output_index": 0, "content_index": 0, "text": "probe"},
                {"type": "response.output_item.done", "output_index": 0, "item": item},
                {"type": "response.completed", "response": response},
            ]
            for event in events:
                self.wfile.write(("data: " + json.dumps(event) + "\n\n").encode())
            self.wfile.flush()

    server = HTTPServer(("127.0.0.1", 0), Receiver)
    Thread(target=server.serve_forever, daemon=True).start()
    with TemporaryDirectory() as directory:
        env = os.environ.copy()
        env.update({"CODEX_HOME": directory, "NEXUS_PROBE_KEY": "not-a-real-credential"})
        args = [executable, "app-server", "--listen", "stdio://", "--disable", "shell_tool",
                "--disable", "multi_agent", "--disable", "apps", "--disable", "plugins",
                "--disable", "view_image", "--disable", "goals",
                "-c", 'model_provider="nexus_probe"',
                "-c", f'model_providers.nexus_probe.base_url="http://127.0.0.1:{server.server_port}/v1"',
                "-c", 'model_providers.nexus_probe.name="Local probe"',
                "-c", 'model_providers.nexus_probe.env_key="NEXUS_PROBE_KEY"',
                "-c", 'model_providers.nexus_probe.wire_api="responses"',
                "-c", 'model_providers.nexus_probe.supports_websockets=false',
                "-c", 'web_search="disabled"', "-c", 'tools.experimental_request_user_input.enabled=false']
        process = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, env=env,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        queue: Queue = Queue()

        def read():
            for line in process.stdout:
                try:
                    queue.put(json.loads(line))
                except ValueError:
                    break
            queue.put(None)

        Thread(target=read, daemon=True).start()

        def send(message):
            process.stdin.write((json.dumps(message) + "\n").encode())
            process.stdin.flush()

        def rpc(identifier, method, params):
            send({"id": identifier, "method": method, "params": params})
            while True:
                value = queue.get(timeout=30)
                if value is None:
                    raise RuntimeError("app-server exited: " + process.stderr.read(4000).decode("utf-8", "replace"))
                if value.get("id") == identifier:
                    if "error" in value:
                        raise RuntimeError("app-server rejected " + method + ": " + str(value["error"]))
                    return value["result"]
                if "id" in value and "method" in value:
                    send({"id": value["id"], "error": {"code": -32601, "message": "denied"}})

        try:
            rpc(1, "initialize", {"clientInfo": {"name": "nexus_probe", "version": "0.0.1"},
                                  "capabilities": {"experimentalApi": True}})
            send({"method": "initialized"})
            thread = rpc(2, "thread/start", {"model": "gpt-5.4", "ephemeral": True,
                                             "environments": [], "approvalPolicy": "never",
                                             "sandbox": "read-only"})["thread"]["id"]
            rpc(3, "turn/start", {"threadId": thread, "environments": [],
                                   "input": [{"type": "text", "text": "Reply hello.", "text_elements": []}]})
            try:
                body = captured.get(timeout=30)
            except Empty:
                raise RuntimeError("no request received by fake provider") from None
            tools = body.get("tools", [])
            deferred = [item for item in body.get("input", [])
                        if isinstance(item, dict) and item.get("type") == "additional_tools"]
            deltas = []
            turn_status = None
            while True:
                event = queue.get(timeout=30)
                if not isinstance(event, dict):
                    raise RuntimeError("app-server exited during turn")
                if event.get("method") == "item/agentMessage/delta":
                    deltas.append(event.get("params", {}).get("delta", ""))
                if event.get("method") == "turn/completed":
                    turn_status = event.get("params", {}).get("turn", {}).get("status")
                    break
            print(json.dumps({"top_level_tools": tools, "additional_tools": deferred,
                              "text": "".join(deltas), "turn_status": turn_status}, ensure_ascii=False))
        finally:
            process.terminate()
            process.wait(timeout=5)
            process.stdin.close()
            process.stdout.close()
            process.stderr.close()
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    main()
