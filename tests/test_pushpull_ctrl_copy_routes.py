# -*- coding: utf-8 -*-
"""Regression tests for v1.2 release Ctrl Push/Pull copy semantics."""
import unittest

from su_modeling_mode.core.pushpull_intent import classify_pushpull_intent, PUSH_PULL_EXTRUDE_OUTWARD, PUSH_PULL_THROUGH_HOLE
from su_modeling_mode.core.pushpull_kernel import BACKEND_CSG, BACKEND_TOPOLOGY, TOPOLOGY_COPLANAR_SUBFACE, PushPullTopologyInfo, select_execution_plan
from su_modeling_mode.core.pushpull_ops import execute_pushpull


class _FakeObj:
    type = "NONE"


class TestPushPullCtrlCopyRoutes(unittest.TestCase):
    def test_default_solid_split_outward_uses_release_csg_route(self):
        intent = classify_pushpull_intent(1.0, through_distance=-2.0)
        plan = select_execution_plan(
            intent,
            PushPullTopologyInfo(kind=TOPOLOGY_COPLANAR_SUBFACE, has_coplanar_neighbors=True),
        )
        self.assertEqual(plan.backend, BACKEND_CSG)

    def test_ctrl_copy_forces_topology_backend_without_changing_intent(self):
        ok, intent = execute_pushpull(
            None,
            _FakeObj(),
            0,
            1.0,
            None,
            through_distance=-2.0,
            ctrl_copy=True,
        )
        self.assertFalse(ok)  # fake object cannot execute; routing metadata is still attached.
        self.assertEqual(intent.mode, PUSH_PULL_EXTRUDE_OUTWARD)
        self.assertEqual(getattr(intent, "planned_backend", None), BACKEND_TOPOLOGY)
        self.assertTrue(getattr(intent, "ctrl_copy", False))
        self.assertIn("Ctrl Push/Pull", getattr(intent, "plan_reason", ""))

    def test_ctrl_copy_does_not_override_true_through_hole(self):
        ok, intent = execute_pushpull(
            None,
            _FakeObj(),
            0,
            -2.0,
            None,
            through_distance=-2.0,
            sticky_through=True,
            ctrl_copy=True,
        )
        self.assertFalse(ok)
        self.assertEqual(intent.mode, PUSH_PULL_THROUGH_HOLE)
        self.assertEqual(getattr(intent, "planned_backend", None), BACKEND_TOPOLOGY)
        self.assertNotIn("copy mode", getattr(intent, "plan_reason", ""))


if __name__ == "__main__":
    unittest.main()
