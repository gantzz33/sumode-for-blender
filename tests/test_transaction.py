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


transaction = load_module("ops/transaction.py", "su_phase1_transaction")


class DummyBM:
    def __init__(self):
        self.freed = False

    def free(self):
        self.freed = True


class TestSUTransaction(unittest.TestCase):
    def test_commit_path(self):
        with transaction.SUTransaction("test", use_undo=False) as tx:
            self.assertTrue(tx._active)
        self.assertFalse(tx._active)

    def test_resource_free(self):
        bm = DummyBM()
        with transaction.SUTransaction("test", use_undo=False) as tx:
            tx.track_bmesh(bm)
        self.assertTrue(bm.freed)

    def test_safe_execute_returns_value(self):
        result = transaction.safe_execute("value", lambda: 42)
        self.assertEqual(result, 42)

    def test_exception_not_swallowed(self):
        def boom():
            raise RuntimeError("boom")
        with self.assertRaises(RuntimeError):
            transaction.safe_execute("boom", boom)


if __name__ == "__main__":
    unittest.main()
