# -*- coding: utf-8 -*-
"""Run Phase 1 unit tests.

Suggested Blender command:
    blender -b -P su_modeling_mode/tests/run_tests.py

This runner intentionally avoids importing the add-on root package so pure core
modules can be tested even outside Blender.
"""

from pathlib import Path
import sys
import unittest

TEST_DIR = Path(__file__).resolve().parent
ADDON_DIR = TEST_DIR.parent
PROJECT_DIR = ADDON_DIR.parent

for p in (str(PROJECT_DIR), str(ADDON_DIR), str(TEST_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

suite = unittest.defaultTestLoader.discover(str(TEST_DIR), pattern="test_*.py")
result = unittest.TextTestRunner(verbosity=2).run(suite)
if not result.wasSuccessful():
    raise SystemExit(1)
