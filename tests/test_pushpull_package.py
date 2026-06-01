# -*- coding: utf-8 -*-
import unittest

from su_modeling_mode.core.pushpull.loops import (
    signed_area_2d,
    ensure_ccw,
    ensure_cw,
    centroid_2d,
    point_in_polygon_2d,
    loop_contains_loop_2d,
    rotate_loop_to_nearest,
)
from su_modeling_mode.core.pushpull.validators import (
    validate_distance,
    is_effective_distance,
    within_relative_tolerance,
)
from su_modeling_mode.core.pushpull.classify import (
    classify_topology_context,
    TOPOLOGY_FREE_SINGLE_FACE,
    TOPOLOGY_SHELL_FACE,
    TOPOLOGY_COPLANAR_SUBFACE,
    TOPOLOGY_UNKNOWN,
)
from su_modeling_mode.core.pushpull.execute import (
    execute_semantic_plan,
    BACKEND_TOPOLOGY,
    BACKEND_CSG,
    BACKEND_NOOP,
)
from su_modeling_mode.core.pushpull.face_context import FaceContext
from su_modeling_mode.core.pushpull_kernel import PushPullExecutionPlan
from su_modeling_mode.core.pushpull_intent import PUSH_PULL_EXTRUDE_OUTWARD


class TestPushPullPurePackage(unittest.TestCase):
    def test_loop_area_and_orientation(self):
        square = [(0, 0), (1, 0), (1, 1), (0, 1)]
        self.assertGreater(signed_area_2d(square), 0)
        self.assertEqual(ensure_ccw(list(reversed(square))), square)
        self.assertEqual(ensure_cw(square), list(reversed(square)))

    def test_centroid_and_contains(self):
        square = [(0, 0), (2, 0), (2, 2), (0, 2)]
        self.assertEqual(centroid_2d(square), (1.0, 1.0))
        self.assertTrue(point_in_polygon_2d((1, 1), square))
        self.assertTrue(point_in_polygon_2d((0, 1), square))
        self.assertFalse(point_in_polygon_2d((3, 1), square))

    def test_loop_contains_loop(self):
        outer = [(0, 0), (4, 0), (4, 4), (0, 4)]
        inner = [(1, 1), (2, 1), (2, 2), (1, 2)]
        outside = [(1, 1), (5, 1), (5, 2), (1, 2)]
        self.assertTrue(loop_contains_loop_2d(outer, inner))
        self.assertFalse(loop_contains_loop_2d(outer, outside))

    def test_rotate_loop_to_nearest(self):
        source = [(0, 0), (1, 0), (1, 1), (0, 1)]
        target = [(1, 1), (0, 1), (0, 0), (1, 0)]
        self.assertEqual(rotate_loop_to_nearest(source, target)[0], (0, 0))

    def test_distance_validation(self):
        self.assertIsNone(validate_distance(0.0001))
        self.assertTrue(is_effective_distance(0.001))
        self.assertTrue(within_relative_tolerance(-1.0, -1.02, ratio=0.035))

    def test_topology_classification(self):
        self.assertEqual(classify_topology_context(None), TOPOLOGY_UNKNOWN)
        self.assertEqual(classify_topology_context(FaceContext(face_index=0, vertex_count=4, is_free_single_face=True)), TOPOLOGY_FREE_SINGLE_FACE)
        self.assertEqual(classify_topology_context(FaceContext(face_index=0, vertex_count=4, has_coplanar_neighbors=True)), TOPOLOGY_COPLANAR_SUBFACE)
        self.assertEqual(classify_topology_context(FaceContext(face_index=0, vertex_count=4, is_shell_face=True)), TOPOLOGY_SHELL_FACE)

    def test_execute_semantic_plan_fallback(self):
        calls = []

        def topology_executor(*args):
            calls.append(BACKEND_TOPOLOGY)
            return False

        def csg_executor(*args):
            calls.append(BACKEND_CSG)
            return True

        plan = PushPullExecutionPlan(
            mode=PUSH_PULL_EXTRUDE_OUTWARD,
            backend=BACKEND_TOPOLOGY,
            allow_fallback=True,
            reason="test",
        )
        ok, used = execute_semantic_plan(None, None, 0, 1.0, None, plan, topology_executor=topology_executor, csg_executor=csg_executor)
        self.assertTrue(ok)
        self.assertEqual(used, BACKEND_CSG)
        self.assertEqual(calls, [BACKEND_TOPOLOGY, BACKEND_CSG])

    def test_execute_semantic_plan_noop(self):
        ok, used = execute_semantic_plan(None, None, 0, 0.0, None, None)
        self.assertFalse(ok)
        self.assertEqual(used, BACKEND_NOOP)


if __name__ == "__main__":
    unittest.main()
