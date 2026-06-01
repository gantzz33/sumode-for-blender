# -*- coding: utf-8 -*-
import unittest

from su_modeling_mode.core.pushpull_intent import (
    classify_pushpull_intent,
    is_through_distance,
    PUSH_PULL_EXTRUDE_OUTWARD,
    PUSH_PULL_CUT_INWARD,
    PUSH_PULL_THROUGH_HOLE,
    PUSH_PULL_NOOP,
)


class TestPushPullIntent(unittest.TestCase):
    def test_noop_for_tiny_distance(self):
        intent = classify_pushpull_intent(0.00001)
        self.assertEqual(intent.mode, PUSH_PULL_NOOP)
        self.assertFalse(intent.is_valid)

    def test_positive_distance_is_outward_extrude(self):
        intent = classify_pushpull_intent(1.2)
        self.assertEqual(intent.mode, PUSH_PULL_EXTRUDE_OUTWARD)
        self.assertTrue(intent.use_csg)

    def test_negative_non_through_is_inward_cut(self):
        intent = classify_pushpull_intent(-0.3, through_distance=-1.0, sticky_through=False)
        self.assertEqual(intent.mode, PUSH_PULL_CUT_INWARD)
        self.assertTrue(intent.use_csg)

    def test_sticky_through_snap_is_through_hole(self):
        intent = classify_pushpull_intent(-1.0, through_distance=-1.0, sticky_through=True)
        self.assertEqual(intent.mode, PUSH_PULL_THROUGH_HOLE)
        self.assertTrue(intent.use_legacy_topology)


    def test_sticky_shallow_inward_push_is_not_through_hole(self):
        intent = classify_pushpull_intent(-0.2, through_distance=-2.0, sticky_through=True)
        self.assertEqual(intent.mode, PUSH_PULL_CUT_INWARD)
        self.assertTrue(intent.use_csg)

    def test_numeric_distance_close_to_back_face_is_through_hole(self):
        self.assertTrue(is_through_distance(-1.0, -1.01, sticky=False))
        intent = classify_pushpull_intent(-1.0, through_distance=-1.01, sticky_through=False)
        self.assertEqual(intent.mode, PUSH_PULL_THROUGH_HOLE)

    def test_reference_snap_distance_is_used_before_classification(self):
        intent = classify_pushpull_intent(
            0.2,
            has_reference_snap=True,
            reference_distance=-0.8,
            through_distance=-0.8,
            sticky_through=True,
        )
        self.assertEqual(intent.mode, PUSH_PULL_THROUGH_HOLE)


if __name__ == "__main__":
    unittest.main()
