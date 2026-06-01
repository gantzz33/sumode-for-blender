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


numeric = load_module("core/numeric_input.py", "su_phase1_numeric_input")


class TestNumericInput(unittest.TestCase):
    def test_empty_input(self):
        ni = numeric.NumericInput()
        self.assertIsNone(ni.parse_2d_input())

    def test_single_number_is_square_mm_to_m(self):
        ni = numeric.NumericInput()
        ni.buffer = "3000"
        self.assertEqual(ni.parse_2d_input(), (3.0, 3.0))

    def test_comma_dimensions(self):
        ni = numeric.NumericInput()
        ni.buffer = "4000,3000"
        self.assertEqual(ni.parse_2d_input(), (4.0, 3.0))

    def test_negative_value_does_not_crash(self):
        ni = numeric.NumericInput()
        ni.buffer = "-200"
        self.assertEqual(ni.parse_2d_input(), (-0.2, -0.2))

    def test_invalid_string_returns_none(self):
        ni = numeric.NumericInput()
        ni.buffer = "abc"
        self.assertIsNone(ni.parse_2d_input())


if __name__ == "__main__":
    unittest.main()
