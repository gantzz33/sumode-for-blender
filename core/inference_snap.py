# su_modeling_mode/core/inference_snap.py

"""
SketchUp-style inference snapping helpers for SU Modeling Mode.

This module is intentionally self-contained and conservative:
- It does not modify Blender state.
- It works in object mode during modal tools.
- It returns world-space snap points plus a display label/color.

Implemented snap types:
    ENDPOINT, MIDPOINT, PERPENDICULAR, CENTER, ON_EDGE, ON_FACE
"""

import math
from dataclasses import dataclass
from mathutils import Vector
from bpy_extras.view3d_utils import (
    location_3d_to_region_2d,
    region_2d_to_origin_3d,
    region_2d_to_vector_3d,
)


@dataclass
class SnapResult:
    point: Vector
    kind: str = "NONE"
    label: str = ""
    color: tuple = (1.0, 1.0, 1.0, 1.0)
    distance_px: float = 999999.0
    obj: object = None
    extra: object = None


SNAP_COLORS = {
    # Match Move tool visual language: vertex/endpoints green, midpoints red,
    # edge/guide points cyan, face/center/origin style points yellow.
    "ENDPOINT": (0.15, 1.0, 0.15, 1.0),
    "MIDPOINT": (1.0, 0.1, 0.1, 1.0),
    "PERPENDICULAR": (1.0, 0.2, 1.0, 1.0),
    "CENTER": (1.0, 0.85, 0.1, 1.0),
    "ON_EDGE": (0.0, 0.8, 1.0, 1.0),
    "ON_FACE": (1.0, 0.85, 0.1, 1.0),
}

SNAP_LABELS = {
    "ENDPOINT": "端点",
    "MIDPOINT": "中点",
    "PERPENDICULAR": "垂足",
    "CENTER": "圆心",
    "ON_EDGE": "边上",
    "ON_FACE": "面上",
}

# Lower score wins. This keeps exact geometric points stronger than generic face/edge hits.
SNAP_PRIORITY = {
    "ENDPOINT": 0,
    "CENTER": 1,
    "MIDPOINT": 2,
    "PERPENDICULAR": 3,
    "ON_EDGE": 4,
    "ON_FACE": 5,
}


class InferenceSnapper:
    """Screen-space inference snap scanner."""

    endpoint_px = 14.0
    midpoint_px = 13.0
    center_px = 14.0
    perpendicular_px = 13.0
    edge_px = 10.0
    face_px = 16.0
    max_objects = 250
    max_edges_per_mesh = 25000

    def __init__(self):
        self._center_cache = {}

    def clear_cache(self):
        self._center_cache.clear()

    def find(self, context, mouse_pos, source_point=None, exclude_objects=None):
        """Return the best SnapResult near the mouse, or None."""
        region = context.region
        rv3d = context.region_data
        if not region or not rv3d:
            return None

        mx, my = float(mouse_pos[0]), float(mouse_pos[1])
        exclude_objects = set(exclude_objects or [])
        best = None

        def add_candidate(kind, point, distance_px, obj=None, extra=None):
            nonlocal best
            if point is None:
                return
            if distance_px is None or math.isnan(distance_px):
                return
            result = SnapResult(
                point=Vector(point),
                kind=kind,
                label=SNAP_LABELS.get(kind, kind),
                color=SNAP_COLORS.get(kind, (1.0, 1.0, 1.0, 1.0)),
                distance_px=float(distance_px),
                obj=obj,
                extra=extra,
            )
            if best is None:
                best = result
                return
            p0 = SNAP_PRIORITY.get(result.kind, 99)
            p1 = SNAP_PRIORITY.get(best.kind, 99)
            # Stronger inference wins; within same type, choose closest screen distance.
            if p0 < p1 or (p0 == p1 and result.distance_px < best.distance_px):
                best = result

        objects = [o for o in context.visible_objects if o.type in {'MESH', 'CURVE'} and o not in exclude_objects]
        if len(objects) > self.max_objects:
            # Avoid freezing huge scenes. Nearby visible objects are usually enough for modeling inference.
            objects = objects[:self.max_objects]

        # 1) Mesh vertex/edge based snaps: endpoint, midpoint, perpendicular, on edge.
        for obj in objects:
            if obj.type == 'CURVE':
                for p in self._curve_endpoint_points(obj):
                    p2 = location_3d_to_region_2d(region, rv3d, p)
                    if p2 is None:
                        continue
                    d = math.hypot(p2.x - mx, p2.y - my)
                    if d <= self.endpoint_px:
                        add_candidate("ENDPOINT", p, d, obj=obj)
                continue

            mesh = obj.data
            world = obj.matrix_world
            verts = mesh.vertices

            # Endpoints: all mesh vertices.
            for v in verts:
                p = world @ v.co
                p2 = location_3d_to_region_2d(region, rv3d, p)
                if p2 is None:
                    continue
                d = math.hypot(p2.x - mx, p2.y - my)
                if d <= self.endpoint_px:
                    add_candidate("ENDPOINT", p, d, obj=obj, extra=v.index)

            # Edges, midpoints, perpendicular points and generic on-edge.
            edge_count = 0
            for e in mesh.edges:
                edge_count += 1
                if edge_count > self.max_edges_per_mesh:
                    break
                a = world @ verts[e.vertices[0]].co
                b = world @ verts[e.vertices[1]].co
                a2 = location_3d_to_region_2d(region, rv3d, a)
                b2 = location_3d_to_region_2d(region, rv3d, b)
                if a2 is None or b2 is None:
                    continue

                # Midpoint.
                mid = (a + b) * 0.5
                mid2 = location_3d_to_region_2d(region, rv3d, mid)
                if mid2 is not None:
                    d_mid = math.hypot(mid2.x - mx, mid2.y - my)
                    if d_mid <= self.midpoint_px:
                        add_candidate("MIDPOINT", mid, d_mid, obj=obj, extra=e.index)

                # Perpendicular from current source point to this edge.
                if source_point is not None:
                    foot, t = closest_point_on_segment_3d(source_point, a, b)
                    if 0.0 <= t <= 1.0:
                        foot2 = location_3d_to_region_2d(region, rv3d, foot)
                        if foot2 is not None:
                            d_foot = math.hypot(foot2.x - mx, foot2.y - my)
                            if d_foot <= self.perpendicular_px:
                                add_candidate("PERPENDICULAR", foot, d_foot, obj=obj, extra=e.index)

                # On edge by 2D screen projection, then interpolate to 3D.
                p2, t2, d_edge = closest_point_on_segment_2d((mx, my), (a2.x, a2.y), (b2.x, b2.y))
                if 0.0 <= t2 <= 1.0 and d_edge <= self.edge_px:
                    p3 = a.lerp(b, t2)
                    add_candidate("ON_EDGE", p3, d_edge, obj=obj, extra=e.index)

            # Circle/arc center heuristic.
            for center in self._object_circle_centers(obj):
                c2 = location_3d_to_region_2d(region, rv3d, center)
                if c2 is None:
                    continue
                d_center = math.hypot(c2.x - mx, c2.y - my)
                if d_center <= self.center_px:
                    add_candidate("CENTER", center, d_center, obj=obj)

        # 2) Face hit: lower priority, useful when there are no stronger point/edge snaps.
        depsgraph = context.evaluated_depsgraph_get()
        ro = region_2d_to_origin_3d(region, rv3d, mouse_pos)
        rd = region_2d_to_vector_3d(region, rv3d, mouse_pos)
        hit, loc, normal, index, obj, matrix = context.scene.ray_cast(depsgraph, ro, rd)
        if hit and obj and obj.type == 'MESH' and obj not in exclude_objects:
            loc2 = location_3d_to_region_2d(region, rv3d, loc)
            if loc2 is not None:
                d_face = math.hypot(loc2.x - mx, loc2.y - my)
                if d_face <= self.face_px:
                    add_candidate("ON_FACE", loc, d_face, obj=obj, extra=index)

        return best

    def _object_circle_centers(self, obj):
        """Return rough center points from circular/ngon polygons.

        This is a pragmatic first-stage SU-like center inference:
        - Works well for Blender circle/ngon faces and cylinder caps.
        - Ignores tiny triangles/quads to avoid false positives.
        """
        key = (obj.name, len(obj.data.vertices), len(obj.data.edges), len(obj.data.polygons))
        cached = self._center_cache.get(key)
        if cached is not None:
            return cached

        centers = []
        world = obj.matrix_world
        mesh = obj.data
        for poly in mesh.polygons:
            if len(poly.vertices) < 6:
                continue
            points = [world @ mesh.vertices[i].co for i in poly.vertices]
            center = sum(points, Vector((0.0, 0.0, 0.0))) / len(points)
            radii = [(p - center).length for p in points]
            if not radii:
                continue
            avg_r = sum(radii) / len(radii)
            if avg_r <= 1e-6:
                continue
            max_dev = max(abs(r - avg_r) for r in radii)
            # Accept approximate circular caps/ngons. 8% tolerance is forgiving for imported geometry.
            if max_dev / avg_r <= 0.08:
                # Deduplicate close centers.
                if all((center - c).length > max(avg_r * 0.05, 1e-4) for c in centers):
                    centers.append(center)

        self._center_cache[key] = centers
        return centers

    def _curve_endpoint_points(self, obj):
        points = []
        try:
            world = obj.matrix_world
            for sp in obj.data.splines:
                if sp.type == 'BEZIER':
                    for bp in sp.bezier_points:
                        p = world @ bp.co
                        if all((p - existing).length > 1e-5 for existing in points):
                            points.append(p)
                elif sp.type in {'POLY', 'NURBS'}:
                    for pnt in sp.points:
                        p = world @ Vector((pnt.co.x, pnt.co.y, pnt.co.z))
                        if all((p - existing).length > 1e-5 for existing in points):
                            points.append(p)
        except Exception:
            pass
        return points


# ---------- small geometry helpers ----------

def closest_point_on_segment_3d(p, a, b):
    ab = b - a
    denom = ab.length_squared
    if denom <= 1e-12:
        return Vector(a), 0.0
    t = (p - a).dot(ab) / denom
    t_clamped = max(0.0, min(1.0, t))
    return a + ab * t_clamped, t_clamped


def closest_point_on_segment_2d(p, a, b):
    px, py = p
    ax, ay = a
    bx, by = b
    abx, aby = bx - ax, by - ay
    denom = abx * abx + aby * aby
    if denom <= 1e-12:
        return (ax, ay), 0.0, math.hypot(px - ax, py - ay)
    t = ((px - ax) * abx + (py - ay) * aby) / denom
    t_clamped = max(0.0, min(1.0, t))
    cx = ax + abx * t_clamped
    cy = ay + aby * t_clamped
    return (cx, cy), t_clamped, math.hypot(px - cx, py - cy)
