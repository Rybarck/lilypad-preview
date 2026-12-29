from nexus.atlas.reference_index import KnowledgeUnit, ReferenceIndex, extract_references


def test_incremental_resolution_aliases_and_backlinks():
    index = ReferenceIndex()
    index.upsert(KnowledgeUnit("a", "a.md", "[[Missing]] [[Missing|label]]"))
    assert index.unresolved_links["a"]["Missing"] == 2
    index.upsert(KnowledgeUnit("b", "b.md", "", ("Missing",)))
    assert index.resolved_links["a"]["b"] == 2
    assert index.backlinks["b"]["a"] == 2
    index.upsert(KnowledgeUnit("c", "c.md", "", ("Missing",)))
    assert not index.resolved_links["a"]
    assert index.unresolved_links["a"]["Missing"] == 2
    index.remove("c")
    assert index.resolved_links["a"]["b"] == 2
    index.remove("b")
    assert index.unresolved_links["a"]["Missing"] == 2


def test_references_exclude_code_and_external_links():
    text = "[[A#section|label]] [B](b.md) `[[no]]`\n```\n[[no]]\n```\n[external](https://example.com)"
    refs = extract_references(text)
    assert [r.target for r in refs] == ["A", "b.md"]
    assert all(text[r.start:r.end] == r.text for r in refs)


def test_local_depth_and_limit():
    index = ReferenceIndex()
    for unit in (KnowledgeUnit("a", "a.md", "[[b]]"), KnowledgeUnit("b", "b.md", "[[c]]"), KnowledgeUnit("c", "c.md", "")):
        index.upsert(unit)
    assert index.local_ids("b", 1) == ({"a", "b", "c"}, False)
    assert index.local_ids("a", 1) == ({"a", "b"}, False)
    assert index.local_ids("a", 2, max_nodes=2) == ({"a", "b"}, True)


def test_relative_paths_are_re_resolved_incrementally():
    index = ReferenceIndex()
    index.upsert(KnowledgeUnit("source", "team/source.md", "[[./target]] [[../shared/note]] [[#section]]"))
    assert index.resolved_links["source"] == {"source": 1}
    index.upsert(KnowledgeUnit("local", "team/target.md", ""))
    index.upsert(KnowledgeUnit("other", "other/target.md", ""))
    index.upsert(KnowledgeUnit("shared", "shared/note.md", ""))
    assert index.resolved_links["source"] == {"source": 1, "local": 1, "shared": 1}
    index.remove("local")
    assert index.unresolved_links["source"]["./target"] == 1
    assert index.backlinks["shared"]["source"] == 1
    index.upsert(KnowledgeUnit("second", "other/source.md", "[[./target]]"))
    assert index.pending_key("source", "./target") != index.pending_key("second", "./target")
