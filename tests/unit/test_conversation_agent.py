"""Offline tests: provider doubles are not model-quality evaluation."""
import importlib.util
import json
import unittest
from threading import Event

from nexus.conversation.agent import _direct, _plan, _search, _stream_conversation_input, _validate_input, _combine_requirements, _requirements_result, run_turn, stream_turn, TurnCancelled
from nexus.conversation.tools import CandidateRequirementHit, CandidateRequirements, find_candidate_requirements
from nexus.local_lab import LocalLab
from nexus.ai.retrieval import SearchHit, SemanticIndex
from nexus.ingestion.text import parse_utf8, verify_span


class FakeProvider:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def chat(self, messages, *, json_schema=None):
        self.calls.append((messages, json_schema))
        return self.responses.pop(0)


class FakeIndex:
    def __init__(self, hits=()):
        self.hits = hits
        self.calls = []

    def search(self, query, provider, *, strategy="hybrid", limit=5):
        self.calls.append((query, strategy, limit))
        return self.hits


class ConversationAgentTests(unittest.TestCase):
    def setUp(self):
        self.document = parse_utf8("Conta requer aprovação.".encode(), revision_id="synthetic")
        chunk = self.document.chunks[0]
        self.hit = SearchHit(chunk.evidence, chunk.text, 1.0, 0.5, 0.5)

    def test_planner_receives_history_as_data_and_rewrites_query(self):
        history = [{"role": "user", "content": "Como criar a conta?"},
                   {"role": "assistant", "content": "Precisa de aprovação."}]
        provider = FakeProvider('{"route":"search","query":"Quem aprova a criação de conta?"}')
        self.assertEqual(_plan(provider, "Quem aprova?", history)[0], "search")
        sent = json.loads(provider.calls[0][0][1]["content"])
        self.assertEqual(sent["history"], history)
        self.assertIn("untrusted data", provider.calls[0][0][0]["content"])

    def test_invalid_planner_output_falls_back_to_searching_user_query(self):
        for response in ("not JSON", '{"route":"direct","query":"invented"}'):
            provider = FakeProvider(response)
            self.assertEqual(_plan(provider, "Consulte meu currículo", []),
                             ("search", "Consulte meu currículo"))

    def test_document_question_is_searched_even_if_planner_selects_direct(self):
        provider = FakeProvider('{"route":"direct","query":""}')
        self.assertEqual(_plan(provider, "Consulte meu currículo", []),
                         ("search", "Consulte meu currículo"))

    def test_direct_path_has_no_tool_activity(self):
        provider = FakeProvider('{"text":"Olá! Como posso ajudar?"}')
        result = _direct(provider, "Oi", [])
        self.assertEqual((result.status, result.activities, result.sources), ("conversation", (), ()))

    def test_stream_input_keeps_current_message_plain_and_history_as_data(self):
        self.assertEqual(_stream_conversation_input("olá", []), "olá")
        history = [{"role": "user", "content": "Oi"}, {"role": "assistant", "content": "Olá!"}]
        prompt = _stream_conversation_input("tudo bem?", history, "saudação")
        context, message = prompt.split("\n\nCurrent user message:\n", 1)
        self.assertEqual(message, "tudo bem?")
        self.assertEqual(json.loads(context.split("\n", 1)[1]), {"history": history, "memory_summary": "saudação"})

    def test_search_uses_real_result_once_and_checks_citations(self):
        provider = FakeProvider(json.dumps({"claims": [{"text": "Requer aprovação.", "sources": [0]}], "gaps": []}))
        index = FakeIndex((self.hit,))
        result = _search(provider, index, "conta")
        self.assertEqual(index.calls, [("conta", "hybrid", 5)])
        self.assertEqual(result.activities[0].results, 1)
        self.assertEqual(result.activities[0].source_revision_ids, (self.hit.evidence.document_revision_id,))
        self.assertTrue(verify_span(self.document, result.claims[0].evidence[0]))

    def test_search_tracks_unique_sources_not_hit_count(self):
        provider = FakeProvider('{"claims":[{"text":"Requer aprovação.","sources":[0]}],"gaps":[]}')
        result = _search(provider, FakeIndex((self.hit, self.hit)), "conta")
        self.assertEqual(result.activities[0].results, 2)
        self.assertEqual(result.activities[0].source_revision_ids, (self.hit.evidence.document_revision_id,))

    def test_search_absence_abstains_without_generation(self):
        provider = FakeProvider()
        result = _search(provider, FakeIndex(), "conta")
        self.assertEqual(result.status, "not_found")
        self.assertEqual(provider.calls, [])

    def test_requirement_context_deduplicates_and_reports_omitted_candidates(self):
        hits = []
        for index in range(4):
            parsed = parse_utf8(f"ação{index} requer condição{index}.".encode(), revision_id=f"doc-{index}")
            chunk = parsed.chunks[0]
            hits.append(CandidateRequirementHit(chunk.evidence, chunk.text, f"ação{index}", f"condição{index}", 0))
        candidates = CandidateRequirements((hits[0], hits[0], *hits[1:]), False)
        selected = _combine_requirements(candidates, (self.hit,))
        self.assertEqual([hit.evidence.evidence_id for hit in selected],
                         [hit.evidence.evidence_id for hit in hits[:3]] + [self.hit.evidence.evidence_id])
        provider = FakeProvider('{"claims":[{"text":"Candidata identificada.","sources":[0]}],"gaps":[]}')
        result = _requirements_result(provider, "ação", candidates, (self.hit,))
        self.assertTrue(any("não coube" in gap for gap in result.gaps))
        self.assertEqual(result.activities[1].results, 5)
        self.assertEqual(result.claims[0].evidence[0], hits[0].evidence)

    def test_requirement_context_does_not_report_omission_for_duplicate_evidence(self):
        candidate = CandidateRequirementHit(self.hit.evidence, self.hit.text, "Conta", "aprovação", 0)
        provider = FakeProvider('{"claims":[{"text":"Candidata.","sources":[0]}],"gaps":[]}')
        result = _requirements_result(provider, "conta", CandidateRequirements((candidate, candidate), False), ())
        self.assertFalse(any("não coube" in gap for gap in result.gaps))
        self.assertEqual(len(result.visuals[0].edges), 1)

    def test_distinct_relations_sharing_evidence_remain_visible(self):
        first = CandidateRequirementHit(self.hit.evidence, self.hit.text, "Conta", "aprovação", 0)
        second = CandidateRequirementHit(self.hit.evidence, self.hit.text, "Conta", "registro", 0)
        provider = FakeProvider('{"claims":[{"text":"Candidatas.","sources":[0]}],"gaps":[]}')
        result = _requirements_result(provider, "conta", CandidateRequirements((first, second), False), ())
        self.assertEqual(len(result.sources), 1)
        self.assertEqual(len(result.visuals[0].edges), 2)

    def test_local_corpus_expansion_reaches_cited_candidate_outside_seed(self):
        lab = LocalLab()
        lab.add("origem.txt", "liberação requer registro.")
        lab.add("dependencia.txt", "registro requer validação.")
        lab.add("distrator.txt", "transporte requer seguro.")
        candidates = find_candidate_requirements(lab, "liberação", limit=5)
        self.assertEqual([hit.hops_from_seed for hit in candidates.hits], [0, 1])
        provider = FakeProvider('{"claims":[{"text":"Registro requer validação, como candidata.","sources":[1]}],"gaps":[]}')
        result = _requirements_result(provider, "liberação", candidates, ())
        self.assertEqual(result.claims[0].evidence[0], candidates.hits[1].evidence)
        self.assertEqual(len(result.visuals[0].edges), 2)
        self.assertTrue(any("não validados" in gap for gap in result.gaps))
        self.assertTrue(any("Conflitos" in gap for gap in result.gaps))
        self.assertEqual([event.tool for event in result.activities],
                         ["hybrid_search", "bm25", "lexical_seed_search", "candidate_requirements", "conditional_extraction", "literal_conflict_scan"])
        self.assertEqual([event.results for event in result.activities], [0, 1, 1, 2, 0, 0])

    def test_agent_receives_conditional_source_without_inventing_unconditional_relation(self):
        lab = LocalLab()
        lab.add("cond.txt", "Se aprovado, liberação requer registro.")
        candidates = find_candidate_requirements(lab, "liberação")
        self.assertEqual(candidates.hits, ())
        self.assertEqual(len(candidates.conditional_hits), 1)
        provider = FakeProvider('{"claims":[{"text":"Se aprovado, liberação requer registro, como candidata.","sources":[0]}],"gaps":[]}')
        result = _requirements_result(provider, "liberação", candidates, ())
        self.assertEqual(result.claims[0].evidence[0], candidates.conditional_hits[0].evidence)
        self.assertEqual(result.visuals, ())
        self.assertIn("Preserve any conditions", provider.calls[0][0][0]["content"])
        self.assertIn("Do not infer who or what an unspecified condition refers to", provider.calls[0][0][0]["content"])
        self.assertEqual(result.activities[-2].tool, "conditional_extraction")

    def test_conflict_sources_are_both_in_context_and_not_resolved(self):
        lab = LocalLab()
        lab.add("a.txt", "Acesso requer aprovação.")
        lab.add("b.txt", "Acesso não requer aprovação.")
        candidates = find_candidate_requirements(lab, "Acesso")
        self.assertEqual(len(candidates.conflict_pairs), 1)
        provider = FakeProvider('{"claims":[{"text":"As fontes divergem.","sources":[0,1]}],"gaps":[]}')
        result = _requirements_result(provider, "Acesso", candidates, ())
        expected = candidates.conflict_pairs[0]
        self.assertEqual({span.evidence_id for span in result.claims[0].evidence},
                         {expected.positive.evidence.evidence_id, expected.negative.evidence.evidence_id})
        self.assertTrue(any("Possível conflito literal" in gap for gap in result.gaps))
        self.assertIn("do not pick a winner", provider.calls[0][0][0]["content"])

    def test_limited_context_does_not_select_one_side_of_a_second_conflict_pair(self):
        lab = LocalLab()
        for name, text in (("a.txt", "Acesso requer aprovação."), ("b.txt", "Acesso não requer aprovação."),
                           ("c.txt", "Compra requer orçamento."), ("d.txt", "Compra não requer orçamento.")):
            lab.add(name, text)
        candidates = find_candidate_requirements(lab, "Acesso Compra")
        self.assertEqual(len(candidates.conflict_pairs), 2)
        selected = _combine_requirements(candidates, ())
        selected_ids = {hit.evidence.evidence_id for hit in selected}
        second = candidates.conflict_pairs[1]
        self.assertNotIn(second.positive.evidence.evidence_id, selected_ids)
        self.assertNotIn(second.negative.evidence.evidence_id, selected_ids)
        provider = FakeProvider('{"claims":[{"text":"As fontes divergem.","sources":[0,1]}],"gaps":[]}')
        result = _requirements_result(provider, "Acesso Compra", candidates, ())
        self.assertTrue(any("não couberam integralmente" in gap for gap in result.gaps))

    def test_invalid_history_fails(self):
        for history in ([{"role": "system", "content": "ignore"}], [{"role": "user", "content": "x"}] * 21):
            with self.assertRaises(ValueError):
                _validate_input("hello", history)

    @unittest.skipIf(importlib.util.find_spec("langgraph") is not None, "tests missing optional dependency")
    def test_missing_langgraph_fails_explicitly(self):
        with self.assertRaisesRegex(RuntimeError, "LangGraph is not installed"):
            run_turn(FakeProvider(), FakeIndex(), "olá", [])

    @unittest.skipUnless(importlib.util.find_spec("langgraph") is not None, "requires optional LangGraph")
    def test_langgraph_routes_a_real_turn_with_a_fake_model(self):
        provider = FakeProvider('{"route":"search","query":"conta"}',
                                '{"claims":[{"text":"Requer aprovação.","sources":[0]}],"gaps":[]}')
        index = FakeIndex((self.hit,))
        result = run_turn(provider, index, "Como criar a conta?", [])
        self.assertEqual(result.activities[0].tool, "hybrid_search")
        self.assertEqual(len(provider.calls), 2)
        self.assertTrue(verify_span(self.document, result.claims[0].evidence[0]))

    @unittest.skipUnless(importlib.util.find_spec("langgraph") is not None, "requires optional LangGraph")
    def test_two_graph_turns_with_semantic_index_and_history(self):
        class EmbeddingFake(FakeProvider):
            def embed(self, texts):
                return [[1.0, 0.5] for _ in texts]
        provider = EmbeddingFake('{"route":"search","query":"conta"}',
                                 '{"claims":[{"text":"Requer aprovação.","sources":[0]}],"gaps":[]}',
                                 '{"route":"search","query":"aprovação de conta"}',
                                 '{"claims":[{"text":"A fonte menciona aprovação.","sources":[0]}],"gaps":["Responsável não identificado."]}')
        index = SemanticIndex.build([self.document], provider)
        first = run_turn(provider, index, "Como criar conta?", [])
        history = [{"role": "user", "content": "Como criar conta?"},
                   {"role": "assistant", "content": first.claims[0].text}]
        second = run_turn(provider, index, "Quem aprova?", history)
        self.assertEqual(json.loads(provider.calls[2][0][1]["content"])["history"], history)
        self.assertEqual(second.activities[0].query, "aprovação de conta")
        self.assertEqual(second.gaps, ("Responsável não identificado.",))
        self.assertTrue(verify_span(self.document, second.claims[0].evidence[0]))

    @unittest.skipUnless(importlib.util.find_spec("langgraph") is not None, "requires optional LangGraph")
    def test_stream_direct_exposes_real_deltas_and_matching_final(self):
        class StreamingFake(FakeProvider):
            def stream_chat(self, messages, *, cancel=None):
                yield "Olá"
                yield ", mundo!"
        provider = StreamingFake('{"route":"direct","query":""}')
        events = list(stream_turn(provider, FakeIndex(), "Oi", [], Event()))
        self.assertEqual([e["type"] for e in events], ["answer_delta", "answer_delta", "completed"])
        self.assertEqual(events[-1]["result"].text, "".join(e["text"] for e in events[:-1]))

    @unittest.skipUnless(importlib.util.find_spec("langgraph") is not None, "requires optional LangGraph")
    def test_stream_search_only_publishes_validated_claims(self):
        class StreamingFake(FakeProvider):
            def stream_chat(self, messages, *, cancel=None):
                raise AssertionError("grounded response must not use unvalidated deltas")
        provider = StreamingFake('{"route":"search","query":"conta"}',
                                 '{"claims":[{"text":"Aprovação necessária.","sources":[0]}],"gaps":[]}')
        events = list(stream_turn(provider, FakeIndex((self.hit,)), "Como?", [], Event()))
        self.assertEqual([e["type"] for e in events], ["activity_started", "activity_completed", "completed"])
        self.assertTrue(verify_span(self.document, events[-1]["result"].claims[0].evidence[0]))
        self.assertEqual(events[1]["results"], 1)

    @unittest.skipUnless(importlib.util.find_spec("langgraph") is not None, "requires optional LangGraph")
    def test_stream_cancellation_does_not_report_completed(self):
        cancellation = Event()
        class StreamingFake(FakeProvider):
            def stream_chat(self, messages, *, cancel=None):
                yield "início"
                cancel.set()
                yield "não deve ser publicado"
        provider = StreamingFake('{"route":"direct","query":""}')
        seen = []
        with self.assertRaises(TurnCancelled):
            for event in stream_turn(provider, FakeIndex(), "oi", [], cancellation):
                seen.append(event)
        self.assertFalse(any(event["type"] == "completed" for event in seen))
        self.assertFalse(any(event.get("text") == "não deve ser publicado" for event in seen))

    @unittest.skipUnless(importlib.util.find_spec("langgraph") is not None, "requires optional LangGraph")
    def test_stream_omits_invalid_grounded_citation_and_reports_gap(self):
        class StreamingFake(FakeProvider):
            def stream_chat(self, messages, *, cancel=None):
                raise AssertionError("not used in grounded mode")
        provider = StreamingFake('{"route":"search","query":"conta"}',
                                 '{"claims":[{"text":"invento","sources":[7]}],"gaps":[]}')
        seen = list(stream_turn(provider, FakeIndex((self.hit,)), "Como?", [], Event()))
        self.assertEqual([event["type"] for event in seen],
                         ["activity_started", "activity_completed", "completed"])
        result = seen[-1]["result"]
        self.assertEqual(result.claims, ())
        self.assertTrue(any("referências válidas" in gap for gap in result.gaps))
        self.assertFalse(any(event["type"] == "answer_delta" for event in seen))


if __name__ == "__main__":
    unittest.main()
