# -*- coding: utf-8 -*-
"""Pure polygon/loop helpers used by the Push/Pull topology layer.

The helpers accept simple 2D pairs so they remain testable outside Blender.
"""

from __future__ import annotations

import math

EPS = 1e-9


def xy(p):
    return float(p[0]), float(p[1])


def signed_area_2d(points):
    pts = [xy(p) for p in points]
    if len(pts) < 3:
        return 0.0
    total = 0.0
    for i, (x0, y0) in enumerate(pts):
        x1, y1 = pts[(i + 1) % len(pts)]
        total += x0 * y1 - x1 * y0
    return total * 0.5


def is_ccw(points):
    return signed_area_2d(points) > 0.0


def ensure_ccw(points):
    pts = list(points)
    return pts if is_ccw(pts) else list(reversed(pts))


def ensure_cw(points):
    pts = list(points)
    return list(reversed(pts)) if is_ccw(pts) else pts


def centroid_2d(points):
    pts = [xy(p) for p in points]
    if not pts:
        return (0.0, 0.0)
    area = signed_area_2d(pts)
    if abs(area) < EPS:
        return (
            sum(p[0] for p in pts) / len(pts),
            sum(p[1] for p in pts) / len(pts),
        )
    cx = 0.0
    cy = 0.0
    for i, (x0, y0) in enumerate(pts):
        x1, y1 = pts[(i + 1) % len(pts)]
        cross = x0 * y1 - x1 * y0
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross
    factor = 1.0 / (6.0 * area)
    return cx * factor, cy * factor


def bbox_2d(points):
    pts = [xy(p) for p in points]
    if not pts:
        return (0.0, 0.0, 0.0, 0.0)
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def point_segment_distance_2d(p, a, b):
    px, py = xy(p)
    ax, ay = xy(a)
    bx, by = xy(b)
    abx = bx - ax
    aby = by - ay
    denom = abx * abx + aby * aby
    if denom < EPS:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * abx + (py - ay) * aby) / denom))
    cx = ax + abx * t
    cy = ay + aby * t
    return math.hypot(px - cx, py - cy)


def point_in_polygon_2d(point, polygon, *, include_boundary=True, eps=1e-7):
    pts = [xy(p) for p in polygon]
    if len(pts) < 3:
        return False
    p = xy(point)
    if include_boundary:
        for i, a in enumerate(pts):
            b = pts[(i + 1) % len(pts)]
            if point_segment_distance_2d(p, a, b) <= eps:
                return True
    inside = False
    px, py = p
    for i, (ax, ay) in enumerate(pts):
        bx, by = pts[(i + 1) % len(pts)]
        if (ay > py) != (by > py):
            x_cross = (bx - ax) * (py - ay) / ((by - ay) if abs(by - ay) > EPS else EPS) + ax
            if px < x_cross:
                inside = not inside
    return inside


def loop_contains_loop_2d(outer, inner, *, eps=1e-7):
    outer_pts = list(outer)
    inner_pts = list(inner)
    if len(outer_pts) < 3 or len(inner_pts) < 3:
        return False
    return all(point_in_polygon_2d(p, outer_pts, include_boundary=True, eps=eps) for p in inner_pts)


def rotate_loop_to_nearest(source, target):
    """Rotate target so target[0] is nearest to source[0].

    Useful when front/back rings have the same cardinality but different start
    indices.  The function does not reverse orientation.
    """
    src = list(source)
    dst = list(target)
    if not src or not dst:
        return dst
    sx, sy = xy(src[0])
    best_i = min(range(len(dst)), key=lambda i: (xy(dst[i])[0] - sx) ** 2 + (xy(dst[i])[1] - sy) ** 2)
    return dst[best_i:] + dst[:best_i]
