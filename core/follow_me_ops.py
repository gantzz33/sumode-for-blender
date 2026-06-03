# -*- coding: utf-8 -*-
"""SketchUp-style Follow Me helpers backed by Blender Curve bevel geometry."""

try:
    import bpy
except Exception:  # pragma: no cover - unit tests can import pure helpers
    bpy = None

try:
    from mathutils import Vector
except Exception:  # pragma: no cover
    Vector = None


PATH_TOL = 0.001
CURVE_SAMPLE_STEPS = 24


def point_key(point, tolerance=PATH_TOL):
    tol = float(tolerance) if tolerance else PATH_TOL
    return tuple(int(round(float(c) / tol)) for c in point[:3])


def point_distance(a, b):
    return sum((float(a[i]) - float(b[i])) ** 2 for i in range(3)) ** 0.5


def dedupe_points(points, tolerance=PATH_TOL):
    out = []
    for p in points or []:
        pt = (float(p[0]), float(p[1]), float(p[2]))
        if not out or point_distance(out[-1], pt) > tolerance:
            out.append(pt)
    return out


def assemble_path_from_segments(segments, tolerance=PATH_TOL):
    """Return ``(points, cyclic)`` from connected segment polylines."""
    normalized = []
    for segment in segments or []:
        pts = dedupe_points(segment, tolerance)
        if len(pts) < 2:
            continue
        normalized.append(pts)
    if not normalized:
        return [], False

    endpoint_counts = {}
    for pts in normalized:
        for key in (point_key(pts[0], tolerance), point_key(pts[-1], tolerance)):
            endpoint_counts[key] = endpoint_counts.get(key, 0) + 1

    open_keys = {key for key, count in endpoint_counts.items() if count == 1}
    if open_keys:
        desired_start = min(open_keys)
        start_index = next(
            (i for i, pts in enumerate(normalized) if point_key(pts[0], tolerance) == desired_start or point_key(pts[-1], tolerance) == desired_start),
            0,
        )
        start_pts = normalized[start_index]
        if point_key(start_pts[0], tolerance) != desired_start:
            start_pts = list(reversed(start_pts))
    else:
        start_index = 0
        start_pts = normalized[0]

    unused = set(range(len(normalized)))
    unused.remove(start_index)
    path = list(start_pts)

    while unused:
        cur_key = point_key(path[-1], tolerance)
        found = None
        for idx in list(unused):
            pts = normalized[idx]
            a_key = point_key(pts[0], tolerance)
            b_key = point_key(pts[-1], tolerance)
            if a_key == cur_key:
                found = (idx, pts)
                break
            if b_key == cur_key:
                found = (idx, list(reversed(pts)))
                break
        if found is None:
            break
        idx, pts = found
        path.extend(pts[1:])
        unused.remove(idx)

    if unused:
        return [], False

    cyclic = len(path) > 2 and point_distance(path[0], path[-1]) <= tolerance
    if cyclic:
        path[-1] = path[0]
    return dedupe_points(path, tolerance), cyclic


def _tuple_from_vector(v):
    return (float(v.x), float(v.y), float(v.z))


def _bezier_point(p0, h0, h1, p3, t):
    u = 1.0 - float(t)
    return p0 * (u ** 3) + h0 * (3.0 * u * u * t) + h1 * (3.0 * u * t * t) + p3 * (t ** 3)


def _curve_segments(obj, sample_steps=CURVE_SAMPLE_STEPS):
    out = []
    if obj is None or getattr(obj, "type", None) != 'CURVE':
        return out
    mw = obj.matrix_world
    for sp in getattr(obj.data, "splines", []) or []:
        if sp.type == 'BEZIER':
            points = list(sp.bezier_points)
            if len(points) < 2:
                continue
            pairs = [(points[i], points[i + 1]) for i in range(len(points) - 1)]
            if getattr(sp, "use_cyclic_u", False) and len(points) > 2:
                pairs.append((points[-1], points[0]))
            for a, b in pairs:
                pts = []
                for i in range(max(2, int(sample_steps)) + 1):
                    t = i / max(2, int(sample_steps))
                    pts.append(_tuple_from_vector(mw @ _bezier_point(a.co, a.handle_right, b.handle_left, b.co, t)))
                out.append(pts)
        elif sp.type in {'POLY', 'NURBS'}:
            pts = [_tuple_from_vector(mw @ Vector((p.co.x, p.co.y, p.co.z))) for p in sp.points]
            for i in range(len(pts) - 1):
                out.append([pts[i], pts[i + 1]])
            if getattr(sp, "use_cyclic_u", False) and len(pts) > 2:
                out.append([pts[-1], pts[0]])
    return out


def _mesh_segments(obj):
    out = []
    if obj is None or getattr(obj, "type", None) != 'MESH':
        return out
    mw = obj.matrix_world
    data = obj.data
    verts = getattr(data, "vertices", [])
    for edge in getattr(data, "edges", []) or []:
        try:
            a = mw @ verts[edge.vertices[0]].co
            b = mw @ verts[edge.vertices[1]].co
            out.append([_tuple_from_vector(a), _tuple_from_vector(b)])
        except Exception:
            continue
    return out


def _set_curve_enum(curve, prop_name, candidates):
    if curve is None:
        return False
    value = None
    try:
        enum_items = curve.bl_rna.properties[prop_name].enum_items.keys()
    except Exception:
        enum_items = ()
    for candidate in candidates or []:
        if candidate in enum_items:
            value = candidate
            break
    if value is None:
        value = next((candidate for candidate in candidates or [] if candidate is not None), None)
    if value is None:
        return False
    try:
        setattr(curve, prop_name, value)
        return True
    except Exception:
        return False


def _filtered_objects(objects, exclude_objects=None):
    excluded_ids = {id(obj) for obj in (exclude_objects or []) if obj is not None}
    return [obj for obj in (objects or []) if obj is not None and id(obj) not in excluded_ids]


def _segments_for_objects(objects, include_types=None):
    include_types = set(include_types or {'CURVE', 'MESH'})
    segments = []
    for obj in objects or []:
        obj_type = getattr(obj, "type", None)
        if obj_type not in include_types:
            continue
        if obj_type == 'CURVE':
            segments.extend(_curve_segments(obj))
        elif obj_type == 'MESH':
            segments.extend(_mesh_segments(obj))
    return segments


def _path_from_segments(segments):
    points, cyclic = assemble_path_from_segments(segments, tolerance=PATH_TOL)
    if len(points) < 2:
        return [], False, "Please select a continuous path before using Follow Me"
    return points, cyclic, ""


def collect_selected_path(context, exclude_objects=None):
    if bpy is None or context is None:
        return [], False, "Blender context is unavailable"
    objects = _filtered_objects(getattr(context, "selected_objects", []) or [], exclude_objects=exclude_objects)

    # If a curve is selected, treat it as the intended Follow Me path first.
    # This avoids a selected profile mesh polluting the path with its face edges.
    curve_segments = _segments_for_objects(objects, include_types={'CURVE'})
    if curve_segments:
        points, cyclic, msg = _path_from_segments(curve_segments)
        if not msg:
            return points, cyclic, ""

    return _path_from_segments(_segments_for_objects(objects))


def _make_path_curve(context, path_points, cyclic=False):
    curve = bpy.data.curves.new("SU_FollowMe_Path", type='CURVE')
    curve.dimensions = '3D'
    curve.resolution_u = 12
    try:
        curve.twist_mode = 'MINIMUM'
    except Exception:
        pass
    sp = curve.splines.new('POLY')
    sp.points.add(len(path_points) - 1)
    for pnt, p in zip(sp.points, path_points):
        pnt.co = (float(p[0]), float(p[1]), float(p[2]), 1.0)
    try:
        sp.use_cyclic_u = bool(cyclic)
    except Exception:
        pass
    obj = bpy.data.objects.new("SU_FollowMe_Path", curve)
    context.collection.objects.link(obj)
    return obj


def _face_profile_points(obj, face_index, path_start):
    mesh = getattr(obj, "data", None)
    if mesh is None or face_index < 0 or face_index >= len(mesh.polygons):
        return [], "Invalid profile face"
    poly = mesh.polygons[face_index]
    if len(poly.vertices) < 3:
        return [], "Profile must be a face"
    mw = obj.matrix_world
    verts = [mw @ mesh.vertices[i].co for i in poly.vertices]
    normal = (mw.to_3x3() @ poly.normal).normalized()
    if normal.length <= 1e-8:
        return [], "Profile face normal is invalid"
    u = (verts[1] - verts[0])
    if u.length <= 1e-8:
        return [], "Profile edge is too short"
    u.normalize()
    v_axis = normal.cross(u).normalized()
    origin = Vector(path_start)
    profile = []
    for p in verts:
        d = p - origin
        profile.append((d.dot(u), d.dot(v_axis), 0.0))
    return profile, ""


def _make_profile_curve(context, profile_points):
    curve = bpy.data.curves.new("SU_FollowMe_Profile", type='CURVE')
    curve.dimensions = '2D'
    curve.resolution_u = 2
    _set_curve_enum(curve, "fill_mode", ("BOTH", "FULL", "FRONT", "BACK", "NONE"))
    sp = curve.splines.new('POLY')
    sp.points.add(len(profile_points) - 1)
    for pnt, p in zip(sp.points, profile_points):
        pnt.co = (float(p[0]), float(p[1]), float(p[2]), 1.0)
    try:
        sp.use_cyclic_u = True
    except Exception:
        pass
    obj = bpy.data.objects.new("SU_FollowMe_Profile", curve)
    context.collection.objects.link(obj)
    obj.hide_viewport = True
    obj.hide_render = True
    return obj


def create_follow_me_sweep(context, path_points, cyclic, profile_obj, profile_face_index, convert_to_mesh=True):
    if bpy is None:
        return False, None, "Blender Python API is unavailable"
    if len(path_points) < 2:
        return False, None, "Path is too short"

    path_obj = None
    profile_curve_obj = None
    try:
        profile_points, msg = _face_profile_points(profile_obj, int(profile_face_index), path_points[0])
        if msg:
            return False, None, msg
        path_obj = _make_path_curve(context, path_points, cyclic=cyclic)
        profile_curve_obj = _make_profile_curve(context, profile_points)

        curve = path_obj.data
        try:
            curve.bevel_mode = 'OBJECT'
        except Exception:
            pass
        curve.bevel_object = profile_curve_obj
        curve.use_fill_caps = True
        curve.resolution_u = 16
        try:
            curve.twist_smooth = 8
        except Exception:
            pass

        if convert_to_mesh:
            try:
                bpy.ops.object.mode_set(mode='OBJECT')
            except Exception:
                pass
            bpy.ops.object.select_all(action='DESELECT')
            path_obj.select_set(True)
            context.view_layer.objects.active = path_obj
            bpy.ops.object.convert(target='MESH')
            path_obj = context.view_layer.objects.active
            path_obj.name = "SU_FollowMe"
            try:
                path_obj.data.name = "SU_FollowMe_Mesh"
            except Exception:
                pass
        else:
            path_obj.name = "SU_FollowMe"

        try:
            bpy.ops.ed.undo_push(message="SU Follow Me")
        except Exception:
            pass
        return True, path_obj, ""
    except Exception as exc:
        if path_obj is not None:
            try:
                bpy.data.objects.remove(path_obj, do_unlink=True)
            except Exception:
                pass
        return False, None, str(exc)
    finally:
        if profile_curve_obj is not None:
            try:
                bpy.data.objects.remove(profile_curve_obj, do_unlink=True)
            except Exception:
                pass
