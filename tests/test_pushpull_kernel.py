# -*- coding: utf-8 -*-
import unittest

try:
    from su_modeling_mode.core.pushpull_intent import classify_pushpull_intent
    from su_modeling_mode.core.pushpull_kernel import (
        BACKEND_TOPOLOGY,
        BACKEND_CSG,
        BACKEND_NOOP,
        TOPOLOGY_FREE_SINGLE_FACE,
        TOPOLOGY_SHELL_FACE,
        TOPOLOGY_COPLANAR_SUBFACE,
        TOPOLOGY_UNKNOWN,
        PushPullTopologyInfo,
        select_execution_plan,
    )
except ModuleNotFoundError:
    from core.pushpull_intent import classify_pushpull_intent
    from core.pushpull_kernel import (
        BACKEND_TOPOLOGY,
        BACKEND_CSG,
        BACKEND_NOOP,
        TOPOLOGY_FREE_SINGLE_FACE,
        TOPOLOGY_SHELL_FACE,
        TOPOLOGY_COPLANAR_SUBFACE,
        TOPOLOGY_UNKNOWN,
        PushPullTopologyInfo,
        select_execution_plan,
    )


class TestPushPullKernel(unittest.TestCase):
    def test_noop_plan(self):
        intent = classify_pushpull_intent(0.0)
        plan = select_execution_plan(intent)
        self.assertEqual(plan.backend, BACKEND_NOOP)
        self.assertFalse(plan.is_valid)

    def test_through_hole_uses_topology_without_fallback(self):
        intent = classify_pushpull_intent(-1.0, through_distance=-1.0, sticky_through=True)
        plan = select_execution_plan(intent, PushPullTopologyInfo(kind=TOPOLOGY_COPLANAR_SUBFACE))
        self.assertEqual(plan.backend, BACKEND_TOPOLOGY)
        self.assertFalse(plan.allow_fallback)

    def test_outward_free_single_face_uses_topology_first(self):
        intent = classify_pushpull_intent(1.0)
        plan = select_execution_plan(intent, PushPullTopologyInfo(kind=TOPOLOGY_FREE_SINGLE_FACE))
        self.assertEqual(plan.backend, BACKEND_TOPOLOGY)
        self.assertTrue(plan.allow_fallback)

    def test_outward_unknown_uses_csg(self):
        intent = classify_pushpull_intent(1.0)
        plan = select_execution_plan(intent, PushPullTopologyInfo(kind=TOPOLOGY_UNKNOWN))
        self.assertEqual(plan.backend, BACKEND_CSG)
        self.assertTrue(plan.allow_fallback)

    def test_inward_shell_face_uses_topology_face_translation(self):
        intent = classify_pushpull_intent(-0.25, through_distance=None)
        plan = select_execution_plan(intent, PushPullTopologyInfo(kind=TOPOLOGY_SHELL_FACE))
        self.assertEqual(plan.backend, BACKEND_TOPOLOGY)
        self.assertTrue(plan.allow_fallback)


if __name__ == "__main__":
    unittest.main()
