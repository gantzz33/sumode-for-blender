# -*- coding: utf-8 -*-
import importlib.util
import unittest
from pathlib import Path


def load_module(rel_path, name):
    base = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location(name, base / rel_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


fsm = load_module("core/fsm.py", "su_phase1_fsm")


class TestSUStateMachine(unittest.TestCase):
    def test_initial_state(self):
        sm = fsm.SUStateMachine()
        self.assertEqual(sm.state, fsm.STATE_IDLE)

    def test_transition_records_previous_state(self):
        sm = fsm.SUStateMachine()
        ok = sm.transition_to(fsm.STATE_FIRST_CLICK)
        self.assertTrue(ok)
        self.assertEqual(sm.previous_state, fsm.STATE_IDLE)
        self.assertEqual(sm.state, fsm.STATE_FIRST_CLICK)

    def test_invalid_state_rejected(self):
        sm = fsm.SUStateMachine()
        self.assertFalse(sm.transition_to("NOT_A_REAL_STATE"))
        self.assertEqual(sm.state, fsm.STATE_IDLE)

    def test_cancel_and_error(self):
        sm = fsm.SUStateMachine()
        self.assertTrue(sm.cancel())
        self.assertEqual(sm.state, fsm.STATE_CANCELLED)
        self.assertTrue(sm.error("boom"))
        self.assertEqual(sm.state, fsm.STATE_ERROR)


if __name__ == "__main__":
    unittest.main()
