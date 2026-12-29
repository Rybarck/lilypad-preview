"""Trusted in-process snapshot building primitives, not an access boundary."""

from .snapshot import ImmutableSnapshot, SnapshotRecord

__all__ = ["ImmutableSnapshot", "SnapshotRecord"]
