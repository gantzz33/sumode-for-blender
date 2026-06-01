# -*- coding: utf-8 -*-
"""Validation helpers for Push/Pull operations."""

from __future__ import annotations

import math

EPS = 1e-9
MIN_DISTANCE = 0.0005
DEFAULT_COPLANAR_DOT = 0.999
DEFAULT_COPLANAR_DIST = 0.001


def safe_float(value, default=None):
    try:
        out = float(value)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(out):
        return default
    return out


def is_effective_distance(distance, min_distance=MIN_DISTANCE):
    d = safe_float(distance, None)
    return d is not None and abs(d) >= min_distance


def validate_distance(distance, min_distance=MIN_DISTANCE):
    """Return a normalized distance or None when it should be treated as no-op."""
    d = safe_float(distance, None)
    if d is None or abs(d) < min_distance:
        return None
    return d


def same_sign(a, b):
    a = safe_float(a, 0.0)
    b = safe_float(b, 0.0)
    return (a >= 0 and b >= 0) or (a <= 0 and b <= 0)


def within_relative_tolerance(value, target, *, min_tolerance=0.002, ratio=0.035):
    value = safe_float(value, None)
    target = safe_float(target, None)
    if value is None or target is None:
        return False
    tolerance = max(min_tolerance, abs(target) * ratio)
    return abs(value - target) <= tolerance


def validate_face_index(face_index, face_count):
    try:
        idx = int(face_index)
        count = int(face_count)
    except (TypeError, ValueError):
        return None
    if idx < 0 or idx >= count:
        return None
    return idx
