# -*- coding: utf-8 -*-
"""Regression tests for the v1.2.30 Push/Pull stable routing baseline.

These tests intentionally do not execute Blender geometry.  They protect the
semantic routing that fixed the split-cube regression:

1. solid split/coplanar lower face outward push -> restored release CSG backend;
2. remaining upper shell face shallow inward push -> topology shell translation;
3. real through-hole intent -> topology through-hole backend;
4. shallow sticky-through drag -> ordinary inward cut, not a through-hole.
"""
import unittest

from su_modeling_mode.core.pushpull_intent import (
    PUSH_PULL_CUT_INWARD,
    PUSH_PULL_EXTRUDE_OUTWARD,
    PUSH_PULL_THROUGH_HOLE,
    classify_pushpull_intent,
)
from su_modeling_mode.core.pushpull_kernel import (
    BACKEND_CSG,
    BACKEND_TOPOLOGY,
    TOPOLOGY_COPLANAR_SUBFACE,
    TOPOLOGY_FREE_SINGLE_FACE,
    TOPOLOGY_SHELL_FACE,
    PushPullTopologyInfo,
    select_execution_plan,
)


class TestPushPullStableRoutes(unittest.TestCase):
    def test_solid_split_lower_outward_uses_release_csg_with_fallback(self):
        intent = classify_pushpull_intent(1.0, through_distance=-2.0)
        plan = select_execution_plan(
            intent,
            PushPullTopologyInfo(kind=TOPOLOGY_COPLANAR_SUBFACE, has_coplanar_neighbors=True),
        )
        self.assertEqual(intent.mode, PUSH_PULL_EXTRUDE_OUTWARD)
        self.assertEqual(plan.backend, BACKEND_CSG)
        self.assertTrue(plan.allow_fallback)
        self.assertIn("restored release CSG", plan.reason)

    def test_shell_upper_shallow_inward_uses_topology_translation(self):
        intent = classify_pushpull_intent(-0.5, through_distance=-2.0, sticky_through=False)
        plan = select_execution_plan(
            intent,
            PushPullTopologyInfo(kind=TOPOLOGY_SHELL_FACE, is_shell_face=True),
        )
        self.assertEqual(intent.mode, PUSH_PULL_CUT_INWARD)
        self.assertEqual(plan.backend, BACKEND_TOPOLOGY)
        self.assertIn("face-translation", plan.reason)

    def test_true_through_hole_still_uses_topology_without_fallback(self):
        intent = classify_pushpull_intent(-2.0, through_distance=-2.0, sticky_through=True)
        plan = select_execution_plan(
            intent,
            PushPullTopologyInfo(kind=TOPOLOGY_COPLANAR_SUBFACE, has_coplanar_neighbors=True),
        )
        self.assertEqual(intent.mode, PUSH_PULL_THROUGH_HOLE)
        self.assertEqual(plan.backend, BACKEND_TOPOLOGY)
        self.assertFalse(plan.allow_fallback)

    def test_sticky_shallow_inward_remains_cut_not_through(self):
        intent = classify_pushpull_intent(-0.3, through_distance=-2.0, sticky_through=True)
        plan = select_execution_plan(
            intent,
            PushPullTopologyInfo(kind=TOPOLOGY_SHELL_FACE, is_shell_face=True),
        )
        self.assertEqual(intent.mode, PUSH_PULL_CUT_INWARD)
        self.assertEqual(plan.backend, BACKEND_TOPOLOGY)

    def test_split_coplanar_inward_uses_topology_recess(self):
        intent = classify_pushpull_intent(-1.0, through_distance=-2.0, sticky_through=False)
        plan = select_execution_plan(
            intent,
            PushPullTopologyInfo(kind=TOPOLOGY_COPLANAR_SUBFACE, has_coplanar_neighbors=True),
        )
        self.assertEqual(intent.mode, PUSH_PULL_CUT_INWARD)
        self.assertEqual(plan.backend, BACKEND_TOPOLOGY)
        self.assertIn("local topology recess", plan.reason)

    def test_free_single_face_inward_uses_topology_prism(self):
        intent = classify_pushpull_intent(-1.0, through_distance=None, sticky_through=False)
        plan = select_execution_plan(
            intent,
            PushPullTopologyInfo(kind=TOPOLOGY_FREE_SINGLE_FACE, is_free_single_face=True),
        )
        self.assertEqual(intent.mode, PUSH_PULL_CUT_INWARD)
        self.assertEqual(plan.backend, BACKEND_TOPOLOGY)
        self.assertIn("free single face inward", plan.reason)

    def test_flat_coplanar_subface_outward_uses_topology_prism(self):
        intent = classify_pushpull_intent(1.0, through_distance=None, sticky_through=False)
        plan = select_execution_plan(
            intent,
            PushPullTopologyInfo(
                kind=TOPOLOGY_COPLANAR_SUBFACE,
                has_coplanar_neighbors=True,
                is_planar_sheet=True,
            ),
        )
        self.assertEqual(intent.mode, PUSH_PULL_EXTRUDE_OUTWARD)
        self.assertEqual(plan.backend, BACKEND_TOPOLOGY)
        self.assertIn("flat coplanar", plan.reason)

    def test_shell_outward_after_inward_recess_uses_translation_topology(self):
        intent = classify_pushpull_intent(1.0, through_distance=-2.0)
        plan = select_execution_plan(
            intent,
            PushPullTopologyInfo(
                kind=TOPOLOGY_SHELL_FACE,
                is_shell_face=True,
                can_translate_shell_along_normal=True,
            ),
        )
        self.assertEqual(intent.mode, PUSH_PULL_EXTRUDE_OUTWARD)
        self.assertEqual(plan.backend, BACKEND_TOPOLOGY)
        self.assertTrue(plan.allow_fallback)
        self.assertIn("face-translation", plan.reason)


    def test_complex_shell_outward_after_inward_recess_uses_topology_extrusion_even_without_translation(self):
        intent = classify_pushpull_intent(1.0, through_distance=-2.0)
        plan = select_execution_plan(
            intent,
            PushPullTopologyInfo(
                kind=TOPOLOGY_SHELL_FACE,
                is_shell_face=True,
                can_translate_shell_along_normal=False,
                has_complex_adjacent_topology=True,
            ),
        )
        self.assertEqual(intent.mode, PUSH_PULL_EXTRUDE_OUTWARD)
        self.assertEqual(plan.backend, BACKEND_TOPOLOGY)
        self.assertTrue(plan.allow_fallback)
        self.assertIn("complex shell outward", plan.reason)

    def test_shell_outward_without_safe_translation_keeps_release_csg(self):
        intent = classify_pushpull_intent(1.0, through_distance=-2.0)
        plan = select_execution_plan(
            intent,
            PushPullTopologyInfo(
                kind=TOPOLOGY_SHELL_FACE,
                is_shell_face=True,
                can_translate_shell_along_normal=False,
            ),
        )
        self.assertEqual(plan.backend, BACKEND_CSG)
        self.assertTrue(plan.allow_fallback)
        self.assertIn("cannot be safely translated", plan.reason)


if __name__ == "__main__":
    unittest.main()

class TestPushPullInwardFirstMirroredRoutes(unittest.TestCase):
    def test_inward_signed_shell_with_flipped_normal_uses_topology_mirrored_region(self):
        intent = classify_pushpull_intent(-1.0, through_distance=None, sticky_through=False)
        plan = select_execution_plan(
            intent,
            PushPullTopologyInfo(
                kind=TOPOLOGY_SHELL_FACE,
                is_shell_face=True,
                has_complex_adjacent_topology=True,
                can_translate_shell_along_normal=False,
                face_normal_points_inward=True,
            ),
        )
        self.assertEqual(intent.mode, PUSH_PULL_CUT_INWARD)
        # Planning still describes the signed user intent.  v1.5.22 normalizes
        # this exact mirrored case in pushpull_ops into a topology region
        # extrusion with (+distance, visual-outward normal) and no CSG fallback.
        self.assertEqual(plan.backend, BACKEND_CSG)
        self.assertTrue(plan.allow_fallback)
        self.assertIn("flipped face normal", plan.reason)

    def test_normal_shell_inward_still_uses_topology(self):
        intent = classify_pushpull_intent(-0.5, through_distance=-2.0, sticky_through=False)
        plan = select_execution_plan(
            intent,
            PushPullTopologyInfo(
                kind=TOPOLOGY_SHELL_FACE,
                is_shell_face=True,
                has_complex_adjacent_topology=True,
                face_normal_points_inward=False,
            ),
        )
        self.assertEqual(plan.backend, BACKEND_TOPOLOGY)
        self.assertIn("face-translation", plan.reason)
