"""Policy rules for the layered organisation: HQ -> clusters -> laboratories -> departments (no database)."""
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.policy import (ChunkLabel, DeptPlace, Grant, Level, Membership, ProjectInfo, Role, User, decide,  # noqa: E402
                        effective_scopes)

NOW = datetime(2026, 12, 1, tzinfo=timezone.utc)

# HQ ── cluster C1 ── lab L1 (d_alloy, d_test) , lab L2 (d_nano)
#    └─ cluster C2 ── lab L3 (d_batt)
#    └─ d_hr (a headquarters division)
PLACES = {
    "d_alloy": DeptPlace(("L1", "C1", "HQ"), lab="L1", cluster="C1"),
    "d_test": DeptPlace(("L1", "C1", "HQ"), lab="L1", cluster="C1"),
    "d_nano": DeptPlace(("L2", "C1", "HQ"), lab="L2", cluster="C1"),
    "d_batt": DeptPlace(("L3", "C2", "HQ"), lab="L3", cluster="C2"),
    "d_hr": DeptPlace(("HQ",)),
}
PROJECTS = {
    "P_joint": ProjectInfo("d_batt", frozenset({"d_nano"})),       # inter-cluster project
    "P_batt": ProjectInfo("d_batt"),
}


def user(uid, role, unit=None, dept=None, **kw):
    return User(uid, role, unit, dept, **kw)


emp_alloy = user("e1", Role.EMPLOYEE, "L1", "d_alloy")
emp_batt = user("e2", Role.EMPLOYEE, "L3", "d_batt")
pi_batt = user("e3", Role.EMPLOYEE, "L3", "d_batt", memberships=frozenset({Membership("P_joint", "pi")}))
member_nano = user("e4", Role.EMPLOYEE, "L2", "d_nano", memberships=frozenset({Membership("P_joint")}))
other_nano = user("e5", Role.EMPLOYEE, "L2", "d_nano")
hod_nano = user("h1", Role.HOD, "L2", "d_nano")
hod_alloy = user("h2", Role.HOD, "L1", "d_alloy")
dir_l1 = user("r1", Role.DIRECTOR, "L1")
dg_c1 = user("r2", Role.DIRECTOR, "C1")
hr_staff = user("e6", Role.EMPLOYEE, "HQ", "d_hr")
hq = user("hq", Role.HQ)


def can(u, label, grants=()):
    return decide(effective_scopes(u, PLACES, grants, NOW, True, PROJECTS), label)


def ch(dept, level=Level.INTERNAL, project=None, shareable=True, partner=False):
    return ChunkLabel(dept, project, level, shareable, partner)


class LevelTests(unittest.TestCase):
    def test_order(self):
        self.assertTrue(Level.PUBLIC < Level.CLUSTER < Level.LAB < Level.INTERNAL < Level.CONFIDENTIAL)

    def test_cluster_level_stays_in_the_cluster(self):
        c = ch("d_nano", Level.CLUSTER)
        self.assertTrue(can(emp_alloy, c))                      # same cluster, other lab
        self.assertFalse(can(emp_batt, c))                      # other cluster
        self.assertFalse(can(hr_staff, c))                      # headquarters division

    def test_lab_level_stays_in_the_laboratory(self):
        c = ch("d_test", Level.LAB)
        self.assertTrue(can(emp_alloy, c))
        self.assertFalse(can(other_nano, c))                    # same cluster, other lab
        self.assertFalse(can(emp_batt, c))

    def test_department_level_stays_in_the_department(self):
        self.assertFalse(can(emp_alloy, ch("d_test", Level.INTERNAL)))

    def test_public_reaches_everyone_including_divisions(self):
        self.assertTrue(can(hr_staff, ch("d_batt", Level.PUBLIC)))
        self.assertTrue(can(emp_batt, ch("d_hr", Level.PUBLIC)))

    def test_division_lab_or_cluster_content_does_not_spread(self):
        self.assertFalse(can(emp_alloy, ch("d_hr", Level.CLUSTER)))
        self.assertFalse(can(emp_alloy, ch("d_hr", Level.LAB)))

    def test_department_restricted_never_uses_the_wider_levels(self):
        self.assertFalse(can(emp_alloy, ch("d_nano", Level.CLUSTER, shareable=False)))
        self.assertFalse(can(emp_alloy, ch("d_batt", Level.PUBLIC, shareable=False)))


class ManagementTests(unittest.TestCase):
    def test_cluster_director_general_sees_the_whole_cluster_only(self):
        for d in ("d_alloy", "d_test", "d_nano"):
            self.assertTrue(can(dg_c1, ch(d, Level.CONFIDENTIAL, shareable=False)), d)
        self.assertFalse(can(dg_c1, ch("d_batt", Level.INTERNAL)))
        self.assertFalse(can(dg_c1, ch("d_hr", Level.INTERNAL)))

    def test_lab_director_sees_own_lab_and_cluster_level_elsewhere(self):
        self.assertTrue(can(dir_l1, ch("d_test", Level.CONFIDENTIAL)))
        self.assertTrue(can(dir_l1, ch("d_nano", Level.CLUSTER)))
        self.assertFalse(can(dir_l1, ch("d_nano", Level.LAB)))
        self.assertFalse(can(dir_l1, ch("d_nano", Level.CONFIDENTIAL)))

    def test_hq_sees_everything(self):
        self.assertTrue(can(hq, ch("d_hr", Level.CONFIDENTIAL, shareable=False)))

    def test_divisions_get_no_automatic_research_access(self):
        self.assertFalse(can(hr_staff, ch("d_alloy", Level.INTERNAL)))


class ProjectTests(unittest.TestCase):
    def test_principal_investigator_reads_confidential_of_that_project_only(self):
        self.assertTrue(can(pi_batt, ch("d_batt", Level.CONFIDENTIAL, "P_joint")))
        self.assertFalse(can(pi_batt, ch("d_batt", Level.CONFIDENTIAL, "P_batt")))
        self.assertFalse(can(emp_batt, ch("d_batt", Level.CONFIDENTIAL, "P_joint")))

    def test_cleared_member_like_principal_investigator(self):
        u = user("x", Role.EMPLOYEE, "L3", "d_batt", memberships=frozenset({Membership("P_batt", cleared=True)}))
        self.assertTrue(can(u, ch("d_batt", Level.CONFIDENTIAL, "P_batt")))

    def test_membership_outside_the_owning_department_gives_no_confidential_by_itself(self):
        self.assertFalse(can(member_nano, ch("d_batt", Level.CONFIDENTIAL, "P_joint")))
        self.assertFalse(can(member_nano, ch("d_batt", Level.INTERNAL, "P_joint")))

    def test_partner_shared_reaches_partner_team_head_and_management(self):
        c = ch("d_batt", Level.INTERNAL, "P_joint", partner=True)
        for u in (member_nano, hod_nano, dg_c1):
            self.assertTrue(can(u, c), u.id)
        self.assertFalse(can(other_nano, c))                    # partner department but not on the team
        self.assertFalse(can(hod_alloy, c))                     # unrelated department
        self.assertFalse(can(dir_l1, c))                        # unrelated laboratory

    def test_partner_sharing_works_in_both_directions(self):
        c = ch("d_nano", Level.INTERNAL, "P_joint", partner=True)       # stored by the PARTNER department
        hod_batt = user("h3", Role.HOD, "L3", "d_batt")
        for u in (pi_batt, hod_batt):                                  # owner's team and head
            self.assertTrue(can(u, c), u.id)
        self.assertFalse(can(emp_batt, c))                             # owner department, not on the team
        self.assertFalse(can(emp_alloy, c))

    def test_partner_sharing_is_limited_to_that_project(self):
        self.assertFalse(can(member_nano, ch("d_batt", Level.INTERNAL, "P_batt", partner=True)))

    def test_unshared_document_of_a_joint_project_stays_private(self):
        self.assertFalse(can(hod_nano, ch("d_batt", Level.INTERNAL, "P_joint", partner=False)))

    def test_department_restricted_beats_partner_sharing(self):
        self.assertFalse(can(member_nano, ch("d_batt", Level.INTERNAL, "P_joint", shareable=False, partner=True)))

    def test_removing_the_partner_ends_access(self):
        without = {"P_joint": ProjectInfo("d_batt"), "P_batt": ProjectInfo("d_batt")}
        scopes = effective_scopes(hod_nano, PLACES, (), NOW, True, without)
        self.assertFalse(decide(scopes, ch("d_batt", Level.INTERNAL, "P_joint", partner=True)))


class GrantTests(unittest.TestCase):
    def test_grant_to_a_cluster_reaches_every_layer_below(self):
        g = Grant("g", "d_batt", "branch", "C1", Level.INTERNAL)
        for u in (emp_alloy, other_nano, hod_nano, dir_l1, dg_c1):
            self.assertTrue(can(u, ch("d_batt"), [g]), u.id)
        self.assertFalse(can(hr_staff, ch("d_batt"), [g]))

    def test_grant_to_a_laboratory(self):
        g = Grant("g", "d_batt", "branch", "L1", Level.INTERNAL)
        self.assertTrue(can(emp_alloy, ch("d_batt"), [g]))
        self.assertFalse(can(other_nano, ch("d_batt"), [g]))

    def test_grant_to_one_person(self):
        g = Grant("g", "d_batt", "user", "e5", Level.CONFIDENTIAL, project_id="P_batt")
        self.assertTrue(can(other_nano, ch("d_batt", Level.CONFIDENTIAL, "P_batt"), [g]))
        self.assertFalse(can(member_nano, ch("d_batt", Level.INTERNAL, "P_batt"), [g]))
        self.assertFalse(can(other_nano, ch("d_batt", Level.INTERNAL, "P_batt", shareable=False), [g]))

    def test_grant_from_own_department_changes_nothing(self):
        g = Grant("g", "d_batt", "user", "e2", Level.CONFIDENTIAL)
        self.assertFalse(can(emp_batt, ch("d_batt", Level.CONFIDENTIAL), [g]))


if __name__ == "__main__":
    unittest.main()
