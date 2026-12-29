import unittest
from unittest.mock import patch

from nexus.security import MemoryAuthorizationPolicy


class MemoryPolicyTests(unittest.TestCase):
    def test_default_deny_explicit_grant_and_tenant_isolation(self):
        policy = MemoryAuthorizationPolicy()
        policy.grant("a", "alice", "public")
        session = policy.issue_session("a", "alice")
        policy.check(session, "a", "public")
        for tenant, scope in (("b", "public"), ("a", "private"), ("a", None), (None, "public")):
            with self.assertRaises(PermissionError):
                policy.check(session, tenant, scope)
        with self.assertRaises(PermissionError):
            policy.check(policy.issue_session("a", "bob"), "a", "public")

    def test_revocation_invalidates_old_sessions_and_new_sessions_obey_policy(self):
        policy = MemoryAuthorizationPolicy()
        policy.grant("a", "alice", "one")
        old = policy.issue_session("a", "alice")
        policy.revoke("a", "alice", "one")
        with self.assertRaises(PermissionError):
            policy.check(old, "a", "one")
        with self.assertRaises(PermissionError):
            policy.check(policy.issue_session("a", "alice"), "a", "one")
        policy.grant("a", "alice", "one")
        with self.assertRaises(PermissionError):
            policy.revalidate(old)
        policy.check(policy.issue_session("a", "alice"), "a", "one")

    def test_sessions_are_issuer_bound_and_values_are_not_credentials(self):
        left, right = MemoryAuthorizationPolicy(), MemoryAuthorizationPolicy()
        for policy in (left, right):
            policy.grant("a", "alice", "one")
        session = left.issue_session("a", "alice")
        with self.assertRaises(PermissionError):
            right.check(session, "a", "one")
        with self.assertRaises(PermissionError):
            left.check({"tenant": "a", "subject": "alice"}, "a", "one")
        with self.assertRaises(PermissionError):
            left.check(type(session)("a", "alice", session.policy_revision), "a", "one")

    def test_grant_capacity_rejects_without_invalidating_and_recovers(self):
        with patch("nexus.security.memory.MAX_GRANTS", 1):
            policy = MemoryAuthorizationPolicy()
            policy.grant("a", "alice", "one")
            session = policy.issue_session("a", "alice")
            policy.grant("a", "alice", "one")  # Idempotent at capacity.
            with self.assertRaisesRegex(ValueError, "grant limit"):
                policy.grant("a", "alice", "two")
            policy.check(session, "a", "one")
            with self.assertRaises(PermissionError):
                policy.check(session, "a", "two")
            policy.revoke("a", "alice", "one")
            policy.grant("a", "alice", "two")
            policy.check(policy.issue_session("a", "alice"), "a", "two")

    def test_session_capacity_rejects_without_invalidating_and_recovers(self):
        with patch("nexus.security.memory.MAX_SESSIONS", 1):
            policy = MemoryAuthorizationPolicy()
            policy.grant("a", "alice", "one")
            session = policy.issue_session("a", "alice")
            with self.assertRaisesRegex(ValueError, "session limit"):
                policy.issue_session("a", "alice")
            policy.check(session, "a", "one")
            policy.revoke("a", "alice", "one")
            with self.assertRaises(PermissionError):
                policy.revalidate(session)
            new_session = policy.issue_session("a", "alice")
            policy.revalidate(new_session)
            with self.assertRaises(PermissionError):
                policy.check(new_session, "a", "one")


if __name__ == "__main__":
    unittest.main()
