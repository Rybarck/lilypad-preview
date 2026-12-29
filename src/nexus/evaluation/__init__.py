"""Offline evaluation of saved outputs; no dependency on the retrieval engine."""

from .evidence import evaluate, load_queries, write_reports

__all__ = ["evaluate", "load_queries", "write_reports"]
