import sys, unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.policy import (ChunkLabel, Grant, Level, Role, User,  # noqa: E402
                        decide, effective_scopes)

NOW = datetime(2026, 11, 20, tzinfo=timezone.utc)
# two branches, two depts each
ORG = {"A-health": "A", "A-energy": "A", "B-health": "B", "B-energy": "B"}


def can(user, chunk, grants=()):
    return decide(effective_scopes(user, ORG, grants, NOW), chunk)


def chunk(leaf, level=Level.INTERNAL, project="P1", shareable=True):
    return ChunkLabel(leaf, project, level, shareable)


emp = User("u1", Role.EMPLOYEE, "A", "A-health")
hod = User("u2", Role.HOD, "A", "A-health")
dirA = User("u3", Role.DIRECTOR, "A")
hq = User("u4", Role.HQ)
empB = User("u5", Role.EMPLOYEE, "B", "B-health")


class PolicyTests(unittest.TestCase):
    def test_employee_own_dept_levels(self):
        self.assertTrue(can(emp, chunk("A-health", Level.INTERNAL)))
        self.assertFalse(can(emp, chunk("A-health", Level.CONFIDENTIAL)))

    def test_hod_sees_confidential_and_dept_only(self):
        self.assertTrue(can(hod, chunk("A-health", Level.CONFIDENTIAL, shareable=False)))

    def test_hod_cannot_read_sibling_dept(self):
        self.assertFalse(can(hod, chunk("A-energy", Level.INTERNAL)))

    def test_director_sees_whole_branch_only(self):
        self.assertTrue(can(dirA, chunk("A-energy", Level.CONFIDENTIAL, shareable=False)))
        self.assertFalse(can(dirA, chunk("B-energy", Level.INTERNAL)))

    def test_hq_sees_everything(self):
        self.assertTrue(can(hq, chunk("B-energy", Level.CONFIDENTIAL, shareable=False)))

    def test_public_readable_across_branches(self):
        self.assertTrue(can(empB, chunk("A-health", Level.PUBLIC)))
        self.assertFalse(can(empB, chunk("A-health", Level.INTERNAL)))

    def test_public_but_dept_only_is_hidden(self):
        self.assertFalse(can(empB, chunk("A-health", Level.PUBLIC, shareable=False)))

    def test_grant_project_and_level_limits(self):
        g = Grant("g1", "A-health", "dept", "B-health", Level.INTERNAL, project_id="P1")
        self.assertTrue(can(empB, chunk("A-health", Level.INTERNAL, "P1"), [g]))
        self.assertFalse(can(empB, chunk("A-health", Level.INTERNAL, "P2"), [g]))
        self.assertFalse(can(empB, chunk("A-health", Level.CONFIDENTIAL, "P1"), [g]))

    def test_grant_never_exposes_dept_only(self):
        g = Grant("g1", "A-health", "dept", "B-health", Level.CONFIDENTIAL)
        self.assertFalse(can(empB, chunk("A-health", Level.INTERNAL, shareable=False), [g]))

    def test_branch_grant_reaches_all_depts_in_branch(self):
        g = Grant("g1", "A-health", "branch", "B", Level.INTERNAL)
        self.assertTrue(can(empB, chunk("A-health"), [g]))
        empB2 = User("u6", Role.EMPLOYEE, "B", "B-energy")
        self.assertTrue(can(empB2, chunk("A-health"), [g]))

    def test_revoked_grant(self):
        g = Grant("g1", "A-health", "dept", "B-health", Level.INTERNAL,
                  revoked_at=NOW - timedelta(minutes=1))
        self.assertFalse(can(empB, chunk("A-health"), [g]))

    def test_revoked_grant_is_dead_even_if_stamped_just_ahead_of_our_clock(self):
        g = Grant("g1", "A-health", "dept", "B-health", Level.INTERNAL,
                  revoked_at=NOW + timedelta(milliseconds=15))
        self.assertFalse(can(empB, chunk("A-health"), [g]))

    def test_expired_grant(self):
        g = Grant("g1", "A-health", "dept", "B-health", Level.INTERNAL,
                  expires_at=NOW - timedelta(days=1))
        self.assertFalse(can(empB, chunk("A-health"), [g]))

    def test_grant_to_other_dept_does_not_apply(self):
        g = Grant("g1", "A-health", "dept", "A-energy", Level.INTERNAL)
        self.assertFalse(can(empB, chunk("A-health"), [g]))


class ClearanceOverrideTests(unittest.TestCase):
    cleared = User("u6", Role.EMPLOYEE, "A", "A-health", clearance=Level.CONFIDENTIAL)

    def test_raises_own_dept_level(self):
        self.assertTrue(can(self.cleared, chunk("A-health", Level.CONFIDENTIAL)))
        self.assertFalse(can(emp, chunk("A-health", Level.CONFIDENTIAL)))

    def test_does_not_open_dept_only_to_other_depts_or_branches(self):
        for leaf in ("A-energy", "B-health", "B-energy"):
            self.assertFalse(can(self.cleared, chunk(leaf, Level.INTERNAL)))
            self.assertFalse(can(self.cleared, chunk(leaf, Level.CONFIDENTIAL)))
            self.assertTrue(can(self.cleared, chunk(leaf, Level.PUBLIC)))   # public tier unchanged

    def test_internal_override_cannot_lower(self):
        low = User("u7", Role.EMPLOYEE, "A", "A-health", clearance=Level.PUBLIC)
        self.assertTrue(can(low, chunk("A-health", Level.INTERNAL)))


class OwnDeptGrantTests(unittest.TestCase):
    def test_grant_from_own_dept_never_raises_own_access(self):
        # branch-wide grant from A-health (max confidential) must not lift A-health's own employee
        g = Grant("g1", "A-health", "branch", "A", Level.CONFIDENTIAL)
        self.assertFalse(can(emp, chunk("A-health", Level.CONFIDENTIAL), [g]))
        g2 = Grant("g2", "A-health", "dept", "A-health", Level.CONFIDENTIAL)
        self.assertFalse(can(emp, chunk("A-health", Level.CONFIDENTIAL), [g2]))

    def test_branch_grant_still_reaches_sibling_depts(self):
        g = Grant("g1", "A-health", "branch", "A", Level.CONFIDENTIAL)
        sibling = User("u9", Role.EMPLOYEE, "A", "A-energy")
        self.assertTrue(can(sibling, chunk("A-health", Level.CONFIDENTIAL), [g]))
        self.assertFalse(can(sibling, chunk("A-health", Level.CONFIDENTIAL, shareable=False), [g]))


if __name__ == "__main__":
    unittest.main()
