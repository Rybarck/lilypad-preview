"""Synthetic, host-only procedural bundle; no external delivery or credentials."""
from dataclasses import asdict
from hashlib import sha256
import json

from nexus.core.documents import DocumentRevision
from nexus.core.models import RetrievalBudget, RetrievalRequest
from nexus.process.internal_bundle import retrieve_internal_bundle
from nexus.process.internal_retrieval import ObligationQuery
from nexus.security.transactional import MemoryEvidenceAuthority
from nexus.storage.snapshot import ImmutableSnapshot, SnapshotRecord


def main() -> None:
    sources = (
        ("ti", "Conta corporativa requer aprovação.", "public"),
        ("rh", "aprovação requer vínculo ativo.", "public"),
        ("norma", "Conta corporativa não requer aprovação.", "public"),
        ("financeiro", "Compra requer orçamento.", "public"),
        ("viagem", "Viagem requer autorização.", "public"),
        ("restrito", "vínculo ativo requer revisão reservada.", "restricted"),
    )
    records = tuple(SnapshotRecord(DocumentRevision("synthetic", name, name, "local://" + name,
                                                   sha256(text.encode()).hexdigest(), scope), text)
                    for name, text, scope in sources)
    snapshot = ImmutableSnapshot("synthetic", records)
    authority = MemoryEvidenceAuthority(snapshot)
    authority.grant("synthetic", "demo", "public")
    for name, _, scope in sources:
        authority.set_scope("synthetic", name, scope)
    session = authority.issue_session("synthetic", "demo", "trusted-host")
    budget = RetrievalBudget(0, 100, 3, 20, 10000, 20)
    request = RetrievalRequest("Conta corporativa", budget, snapshot_id=snapshot.snapshot_id)
    obligations = (ObligationQuery("employment", "Requisito de vínculo", "vínculo ativo"),
                   ObligationQuery("security", "Configuração de segurança", "MFA"))
    bundle = retrieve_internal_bundle(authority, session, request, obligations=obligations)
    print(json.dumps(asdict(bundle), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
