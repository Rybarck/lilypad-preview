"""Build an internal graph from the declared, synthetic Axiom corpus only.

Do not adapt this printing example to protected data: the graph has no ACL view.
"""
from hashlib import sha256

from nexus.atlas.graph import build_candidate_graph
from nexus.core.documents import DocumentRevision, verify_evidence_span
from nexus.local_lab import DEMO
from nexus.storage.snapshot import ImmutableSnapshot, SnapshotRecord


def main() -> None:
    records = []
    for index, (name, text) in enumerate(DEMO):
        digest = sha256(text.encode("utf-8")).hexdigest()
        revision = DocumentRevision("synthetic", name, f"synthetic-{index}-{digest}",
                                    f"synthetic://{name}", digest, "synthetic")
        records.append(SnapshotRecord(revision, text))
    snapshot = ImmutableSnapshot("synthetic", tuple(records))
    graph = build_candidate_graph(snapshot)
    labels = {node.node_id: node.text for node in graph._nodes}
    revisions = {record.revision.revision_id: record for record in snapshot.records}
    print("Atlas interno experimental: candidatos extraídos de fontes sintéticas")
    for edge in graph._edges:
        record = revisions[edge.evidence.document_revision_id]
        quote = verify_evidence_span(record.revision, record.text, edge.evidence)
        print(f"CANDIDATO: {labels[edge.source_id]} REQUIRES {labels[edge.target_id]}")
        print(f"  Fonte: {record.revision.source_uri}; trecho: {quote}")
    print(f"Sentenças examinadas: {graph.sentences_examined}; truncado: {graph.truncated}")
    print("Correspondência textual não valida suporte semântico nem completude.")


if __name__ == "__main__":
    main()
