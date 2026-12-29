"""Conservative, evidence-linked extraction primitives, not an ACL boundary."""

from .extraction import ExtractionResult, RequirementCandidate, extract_requirements

__all__ = ["ExtractionResult", "RequirementCandidate", "extract_requirements"]
