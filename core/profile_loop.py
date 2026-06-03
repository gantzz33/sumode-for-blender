# -*- coding: utf-8 -*-
"""Closed-profile graph helpers used by drawing tools.

The helpers are deliberately Blender-free so the graph logic can be tested
outside Blender.  Points are accepted as any 3-number sequence.
"""

from collections import deque


def point_key(point, tolerance=0.001):
    tol = float(tolerance) if tolerance else 0.001
    return tuple(int(round(float(c) / tol)) for c in point[:3])


def dedupe_polyline(points, tolerance=0.001):
    out = []
    for p in points or []:
        pt = (float(p[0]), float(p[1]), float(p[2]))
        if not out or point_distance(out[-1], pt) > tolerance:
            out.append(pt)
    return out


def point_distance(a, b):
    return sum((float(a[i]) - float(b[i])) ** 2 for i in range(3)) ** 0.5


def _edge_points_for_direction(edge, from_key, to_key):
    points = edge.get("points") or []
    if not points:
        return []
    if edge["a_key"] == from_key and edge["b_key"] == to_key:
        return list(points)
    return list(reversed(points))


def find_closed_profile_points(start, end, segments, tolerance=0.001, max_edges=600):
    """Return a closed loop using ``start -> end`` plus existing segments.

    ``segments`` items must contain ``points`` with at least two 3D points.  The
    function finds an alternate path from ``end`` back to ``start``; that path,
    together with the new line, forms the profile loop.
    """
    start = (float(start[0]), float(start[1]), float(start[2]))
    end = (float(end[0]), float(end[1]), float(end[2]))
    if point_distance(start, end) <= tolerance:
        return None

    start_key = point_key(start, tolerance)
    end_key = point_key(end, tolerance)
    if start_key == end_key:
        return None

    adjacency = {}
    edge_count = 0
    for raw in segments or []:
        points = dedupe_polyline(raw.get("points") if isinstance(raw, dict) else raw, tolerance)
        if len(points) < 2:
            continue
        a_key = point_key(points[0], tolerance)
        b_key = point_key(points[-1], tolerance)
        if a_key == b_key:
            continue
        edge = {
            "a_key": a_key,
            "b_key": b_key,
            "points": points,
        }
        adjacency.setdefault(a_key, []).append((b_key, edge))
        adjacency.setdefault(b_key, []).append((a_key, edge))
        edge_count += 1
        if edge_count > int(max_edges):
            break

    if end_key not in adjacency or start_key not in adjacency:
        return None

    prev = {end_key: None}
    queue = deque([end_key])
    while queue:
        node = queue.popleft()
        if node == start_key:
            break
        for next_key, edge in adjacency.get(node, []):
            if next_key in prev:
                continue
            prev[next_key] = (node, edge)
            queue.append(next_key)

    if start_key not in prev:
        return None

    path_edges = []
    node = start_key
    while prev[node] is not None:
        parent, edge = prev[node]
        path_edges.append((parent, node, edge))
        node = parent
    path_edges.reverse()

    path_points = []
    current = end_key
    for from_key, to_key, edge in path_edges:
        pts = _edge_points_for_direction(edge, from_key, to_key)
        if not pts:
            return None
        if not path_points:
            path_points.extend(pts)
        else:
            path_points.extend(pts[1:])
        current = to_key
    if current != start_key or len(path_points) < 2:
        return None

    loop = [start, end]
    loop.extend(path_points[1:])
    loop = dedupe_polyline(loop, tolerance)
    if len(loop) > 1 and point_distance(loop[0], loop[-1]) <= tolerance:
        loop[-1] = loop[0]
    else:
        loop.append(loop[0])

    unique = []
    for p in loop[:-1]:
        key = point_key(p, tolerance)
        if key not in unique:
            unique.append(key)
    if len(unique) < 3:
        return None
    return loop
