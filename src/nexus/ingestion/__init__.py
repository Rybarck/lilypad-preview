"""Offline text parsing primitives; no access control or retrieval."""
from .text import ParsedText, TextChunk, parse_utf8, verify_span

__all__ = ["ParsedText", "TextChunk", "parse_utf8", "verify_span"]
