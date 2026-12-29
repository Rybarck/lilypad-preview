"""Opt-in real ChatGPT HTTP smoke test, using only synthetic in-memory sources."""
from __future__ import annotations
import argparse
import http.client
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import perf_counter

from nexus.ai.chatgpt import ChatGPTProvider
from nexus.ai.chatgpt_oauth import ChatGPTAuthManager
from nexus.ai.chatgpt_storage import ChatGPTCredentialStore
from nexus.studio.server import StudioServer


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--consent", action="store_true")
    parser.add_argument("--model", default="gpt-6.2-sol")
    args = parser.parse_args()
    if not args.consent:
        parser.error("--consent is required for real model usage")
    manager = ChatGPTAuthManager(ChatGPTCredentialStore(".nexus-data/chatgpt-credentials.sqlite3"), timeout=30)
    profile = manager.active_profile()
    if not profile or not manager._plan_allowed(profile):
        raise RuntimeError("NEXUS ChatGPT session or plan authorization unavailable")
    if args.model not in {item["id"] for item in manager.list_models()}:
        raise RuntimeError("model not present in account catalog")
    class TemporaryModel:
        def active_profile(self):
            current = manager.active_profile()
            return {**current, "selected_model": args.model} if current else None
        def access_token(self, profile_id):
            return manager.access_token(profile_id)
    real = ChatGPTProvider(TemporaryModel(), timeout=60)
    # The provider intentionally exposes no embedding method; Studio uses BM25.
    class Generator:
        def __init__(self):
            self.usage = []
        def chat(self, *args, **kwargs):
            result = real.chat(*args, **kwargs)
            self.usage.append(real.last_usage)
            return result
        def stream_chat(self, *args, **kwargs):
            try:
                yield from real.stream_chat(*args, **kwargs)
            finally:
                self.usage.append(real.last_usage)
    generator = Generator()
    with TemporaryDirectory() as temp:
        server = StudioServer(0, ai_provider=generator, conversation_db=Path(temp) / "conversations.sqlite3",
                              chatgpt_manager=manager)
        server.lab.add("afirmativa.txt", "Acesso requer aprovação.")
        server.lab.add("negativa.txt", "Acesso não requer aprovação.")
        server.lab.add("condicao.txt", "Se aprovado, Acesso requer registro.")
        server.lab.add("distrator.txt", "Transporte requer seguro.")
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        headers = {"Origin": f"http://127.0.0.1:{server.server_port}", "X-Nexus-Token": server.token,
                   "Content-Type": "application/json"}
        def post(path, payload):
            conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=90)
            conn.request("POST", path, json.dumps(payload), headers)
            response = conn.getresponse()
            body = response.read().decode("utf-8")
            status = response.status
            conn.close()
            if status != 200:
                raise RuntimeError(f"HTTP {status} from synthetic local test")
            return body
        try:
            conversation = json.loads(post("/api/conversations", {}))["id"]
            started = perf_counter()
            body = post(f"/api/conversations/{conversation}/stream", {"message": "Quais são os requisitos e divergências para Acesso?"})
            events = [json.loads(part[6:]) for part in body.split("\n\n") if part.startswith("data: ")]
            if not events or events[-1].get("type") != "completed":
                raise RuntimeError("synthetic HTTP stream did not complete")
            metadata = events[-1]["assistant_message"]["metadata"]
            print(json.dumps({"synthetic": True, "model": args.model,
                              "elapsed_seconds": round(perf_counter()-started, 3),
                              "event_types": [event["type"] for event in events],
                              "activities": [item["tool"] for item in metadata["activities"]],
                              "source_documents": [item.get("document") for item in metadata["sources"]],
                              "claims": [claim["text"] for claim in metadata["claims"]],
                              "gaps": metadata["gaps"], "per_call_usage": generator.usage,
                              "total_usage": ({"input_tokens": sum(item["input_tokens"] for item in generator.usage),
                                               "output_tokens": sum(item["output_tokens"] for item in generator.usage)}
                                              if generator.usage and all(item is not None for item in generator.usage) else None),
                              "monetary_cost": None},
                             ensure_ascii=False, indent=2))
        finally:
            server.shutdown()
            server.server_close()
            worker.join(5)


if __name__ == "__main__":
    main()
