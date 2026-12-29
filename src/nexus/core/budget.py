"""Request-scoped budget accounting. This module does not enforce access control."""
from __future__ import annotations

from collections.abc import Callable
from threading import Lock
from time import monotonic

from .models import RetrievalBudget


class BudgetExhausted(RuntimeError):
    """An operation cannot start without exceeding its request limit."""


class CumulativeBudget:
    """Shared request meter. Deadlines and resource usage never reset between phases.

    Depth and fanout are per traversal path/expansion, rather than counters.
    Instances are thread-safe; the injected monotonic clock is intended for tests.
    """

    def __init__(self, limits: RetrievalBudget, *, clock: Callable[[], float] = monotonic) -> None:
        if not isinstance(limits, RetrievalBudget):
            raise ValueError("limits must be a RetrievalBudget")
        self._limits = limits
        self._clock = clock
        self._deadline = clock() + limits.max_latency_ms / 1000
        self._maximum = {
            "tokens": limits.max_tokens,
            "candidates": limits.max_candidates,
            "iterations": limits.max_iterations,
        }
        self._used = {key: 0 for key in self._maximum}
        self._lock = Lock()

    def _check_deadline(self) -> None:
        if self._clock() >= self._deadline:
            raise BudgetExhausted("deadline exceeded")

    def check_deadline(self) -> None:
        with self._lock:
            self._check_deadline()

    def consume(self, resource: str, amount: int, /) -> None:
        if resource not in self._maximum:
            raise ValueError("unknown cumulative budget resource")
        if type(amount) is not int or amount < 0:
            raise ValueError("amount must be a non-negative integer")
        with self._lock:
            self._check_deadline()
            if amount > self._maximum[resource] - self._used[resource]:
                raise BudgetExhausted(f"{resource} exhausted")
            self._used[resource] += amount

    def remaining(self, resource: str, /) -> int:
        if resource not in self._maximum:
            raise ValueError("unknown cumulative budget resource")
        with self._lock:
            return self._maximum[resource] - self._used[resource]

    def check_expansion(self, *, depth: int, fanout: int) -> None:
        """Check actual path depth and requested fanout before graph expansion."""
        if type(depth) is not int or depth < 0 or type(fanout) is not int or fanout < 0:
            raise ValueError("depth and fanout must be non-negative integers")
        with self._lock:
            self._check_deadline()
            if depth > self._limits.max_graph_hops:
                raise BudgetExhausted("graph hop limit exceeded")
            if fanout > self._limits.max_fanout:
                raise BudgetExhausted("graph fanout limit exceeded")
