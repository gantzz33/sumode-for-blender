
# su_modeling_mode/core/mesh_ops.py
# -*- coding: utf-8 -*-
"""
SU Modeling Mode - Mesh Operations V12.34

本版重点修复：
1. 保留 v1.2.12 的稳定闭合实体与贯穿挖洞路径；
2. 将 SU 默认非 Ctrl 推拉产生的侧面 seam 改为局部共面面片合并，
   不再用全局 dissolve，也不只做隐藏标记；
3. 侧面分割后一分为二推拉时，优先把同一侧面的共面面片重建为单个 n-gon，
   使默认推拉更接近 SU 的“拉伸相邻面”效果；
4. 为后续 Ctrl 推拉保留 seam/起点面逻辑入口。
"""

import math
import bpy
import bmesh
from mathutils import Vector
from mathutils.geometry import tessellate_polygon

EPS = 1e-7
COPLANAR_DOT = 0.999
COPLANAR_DIST = 0.001
THROUGH_EPS = 0.04
MIN_DISTANCE = 0.0005


# ---------------------------------------------------------------------------
# Undo / 基础创建
# ---------------------------------------------------------------------------

def _safe_undo_push(message="SU Modeling Operation"):
    try:
        bpy.ops.ed.undo_push(message=message)
    except Exception:
        pass


def create_face_from_vertices(context, vertices_3d):
    if len(vertices_3d) < 3:
        return False

    unique_verts = []
    for v in vertices_3d:
        v = Vector(v)
        if not unique_verts or (v - unique_verts[-1]).length > 0.001:
            unique_verts.append(v)

    if len(unique_verts) > 0 and (unique_verts[-1] - unique_verts[0]).length < 0.001:
        unique_verts.pop()

    if len(unique_verts) < 3:
        return False

    mesh_name = "SU_Face"
    mesh_data = bpy.data.meshes.new(mesh_name)
    obj = bpy.data.objects.new(mesh_name, mesh_data)

    center_3d = sum(unique_verts, Vector((0, 0, 0))) / len(unique_verts)
    obj.location = center_3d
    context.collection.objects.link(obj)

    bm = bmesh.new()
    local_verts = [bm.verts.new(v - center_3d) for v in unique_verts]

    try:
        bm.faces.new(local_verts)
    except Exception as e:
        print(f"自动封面失败: {e}")

    bm.normal_update()
    bm.to_mesh(mesh_data)
    bm.free()

    if context.active_object and context.active_object.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')

    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True)
    context.view_layer.objects.active = obj

    _safe_undo_push("SU Create Face")
    return True


def create_edge_chain(context, vertices_3d):
    if len(vertices_3d) < 2:
        return False

    mesh_name = "SU_Edges"
    mesh_data = bpy.data.meshes.new(mesh_name)
    obj = bpy.data.objects.new(mesh_name, mesh_data)
    context.collection.objects.link(obj)

    bm = bmesh.new()
    bmesh_verts = [bm.verts.new(Vector(v)) for v in vertices_3d]

    for i in range(len(bmesh_verts) - 1):
        try:
            bm.edges.new((bmesh_verts[i], bmesh_verts[i + 1]))
        except ValueError:
            pass

    bm.to_mesh(mesh_data)
    bm.free()

    if context.active_object and context.active_object.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')

    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True)
    context.view_layer.objects.active = obj

    _safe_undo_push("SU Create Edge Chain")
    return True


# ---------------------------------------------------------------------------
# 数学工具
# ---------------------------------------------------------------------------

def _safe_normal(v):
    if v.length < EPS:
        return Vector((0, 0, 1))
    return v.normalized()


def _make_basis(normal):
    n = _safe_normal(normal)
    ref = Vector((0, 0, 1))
    if abs(n.dot(ref)) > 0.95:
        ref = Vector((1, 0, 0))
    u = ref.cross(n).normalized()
    v = n.cross(u).normalized()
    return u, v, n


def _to_2d(p, origin, u, v):
    d = p - origin
    return Vector((d.dot(u), d.dot(v)))


def _from_2d(p, origin, u, v):
    return origin + u * p.x + v * p.y


def _signed_area(poly):
    if len(poly) < 3:
        return 0.0
    s = 0.0
    for i, p in enumerate(poly):
        q = poly[(i + 1) % len(poly)]
        s += p.x * q.y - q.x * p.y
    return s * 0.5


def _point_in_poly(p, poly, eps=1e-6):
    inside = False
    n = len(poly)
    for i in range(n):
        a = poly[i]
        b = poly[(i + 1) % n]
        ab = b - a

        if ab.length > EPS:
            t = max(0.0, min(1.0, (p - a).dot(ab) / ab.dot(ab)))
            c = a + ab * t
            if (p - c).length < eps:
                return True

        if ((a.y > p.y) != (b.y > p.y)):
            x = (b.x - a.x) * (p.y - a.y) / ((b.y - a.y) if abs(b.y - a.y) > EPS else EPS) + a.x
            if p.x < x:
                inside = not inside

    return inside


def _face_center_world(obj, face):
    mw = obj.matrix_world
    return sum((mw @ v.co for v in face.verts), Vector((0, 0, 0))) / len(face.verts)


def _face_normal_world(obj, face):
    return _safe_normal(obj.matrix_world.to_3x3() @ face.normal)


def _face_world_verts(obj, face):
    mw = obj.matrix_world
    return [mw @ v.co for v in face.verts]


def _is_coplanar_world(obj, face_a, face_b):
    na = _face_normal_world(obj, face_a)
    nb = _face_normal_world(obj, face_b)

    if abs(na.dot(nb)) < COPLANAR_DOT:
        return False

    ca = _face_center_world(obj, face_a)
    cb = _face_center_world(obj, face_b)
    return abs((cb - ca).dot(na)) < COPLANAR_DIST


def _face_plane_distance_world(obj, face, point_world):
    return (point_world - _face_center_world(obj, face)).dot(_face_normal_world(obj, face))


def _loop_contains_face_center(obj, loop_verts, normal_world, face, eps=0.03):
    """Return True if face center projects inside the given world loop."""
    if len(loop_verts) < 3:
        return False
    origin = sum((obj.matrix_world @ v.co for v in loop_verts), Vector((0, 0, 0))) / len(loop_verts)
    u, v, _ = _make_basis(normal_world)
    poly2 = [_to_2d(obj.matrix_world @ vv.co, origin, u, v) for vv in loop_verts]
    center2 = _to_2d(_face_center_world(obj, face), origin, u, v)
    return _point_in_poly(center2, poly2, eps=eps)


def _face_uses_only_verts(face, vert_set):
    """True when the whole face is built only from the provided vertices."""
    try:
        return len(face.verts) >= 3 and all(v in vert_set for v in face.verts)
    except Exception:
        return False


def _face_uses_all_verts(face, vert_set):
    """True when the face is exactly the cap made by the loop vertices."""
    try:
        return set(face.verts) == vert_set and len(face.verts) == len(vert_set)
    except Exception:
        return False


def _remove_exact_loop_caps(bm, front_verts, back_verts):
    """Remove real caps at the front/back loop without touching ring faces.

    v1.2.4 tried to delete caps by testing whether a face center projected
    inside the loop.  That was too broad: a rectangular/triangular annular ring
    can have a face center inside the projected footprint, so valid ring/wall
    faces were sometimes deleted.  The visible result was catastrophic: holes
    were still capped, circular/rectangular extrusions lost walls, and split
    cube faces opened into invalid shells.

    This v1.2.5 helper is intentionally strict.  It only removes a face whose
    vertex set is exactly the selected front loop or exactly the projected back
    loop.  Ring faces share some loop vertices plus outer vertices and therefore
    survive.
    """
    front_set = set(front_verts)
    back_set = set(back_verts)
    removed = 0
    for f in list(bm.faces):
        if not f.is_valid:
            continue
        if _face_uses_all_verts(f, front_set) or _face_uses_all_verts(f, back_set):
            try:
                bm.faces.remove(f)
                removed += 1
            except Exception:
                pass
    if removed:
        print(f"[SU PushPull] removed exact loop caps: {removed}")
    return removed


def _remove_loop_caps_by_plane_containment(obj, bm, loop_verts, plane_normal_world, *, eps=0.035):
    """Remove cap faces that lie completely inside a projected loop.

    v1.2.5 only removed caps whose vertex set exactly matched the selected or
    projected loop.  Blender/BMesh often represents a cap as one or more
    triangles that use different vertices or extra center vertices, so rectangle
    and triangle through-pushes could still show a bottom face.

    This helper is still conservative: a candidate must be almost coplanar with
    the loop plane, its normal must be almost parallel to that plane, and every
    vertex of the face must project inside/on the loop.  Side walls and annular
    ring faces fail those tests and are preserved.
    """
    if not loop_verts or len(loop_verts) < 3:
        return 0

    n = _safe_normal(plane_normal_world)
    origin = obj.matrix_world @ loop_verts[0].co
    u, v, _ = _make_basis(n)
    loop2 = [_to_2d(obj.matrix_world @ vv.co, origin, u, v) for vv in loop_verts]

    removed = 0
    for f in list(bm.faces):
        if not f.is_valid or len(f.verts) < 3:
            continue

        fn = _face_normal_world(obj, f)
        if abs(fn.dot(n)) < 0.96:
            continue

        all_inside = True
        coplanar = True
        for fv in f.verts:
            pw = obj.matrix_world @ fv.co
            if abs((pw - origin).dot(n)) > eps:
                coplanar = False
                all_inside = False
                break
            p2 = _to_2d(pw, origin, u, v)
            if not _point_in_poly(p2, loop2, eps=0.035):
                all_inside = False

        if not coplanar:
            continue

        # Some caps are not split to exactly the inner loop vertices.  They can
        # survive as a triangulated/extra-vertex patch whose center is clearly
        # inside the hole.  Removing by center is safe after the back ring has
        # already been rebuilt: true annular ring faces have centers outside the
        # inner loop, while the unwanted cap's center is inside it.
        center2 = _to_2d(_face_center_world(obj, f), origin, u, v)
        center_inside = _point_in_poly(center2, loop2, eps=0.035)

        if all_inside or center_inside:
            try:
                bm.faces.remove(f)
                removed += 1
            except Exception:
                pass

    return removed


def _cleanup_through_hole_caps(obj, bm, front_verts, back_verts, normal_world, back_dist):
    """Remove only true front/back caps after a through-push.

    Exact-loop removal handles simple caps.  Plane-containment removal handles
    triangulated rectangle/triangle caps without deleting ring or wall faces.
    """
    removed = _remove_exact_loop_caps(bm, front_verts, back_verts)
    n = _safe_normal(normal_world)
    # Use a practical modeling tolerance here.  Rectangle/triangle caps created
    # by Blender's tessellation or prior fallback paths can be a few millimeters
    # off the mathematically projected plane in object/world conversion, which
    # made v1.2.6 miss exactly the bottom cap in the user's rectangle/triangle
    # tests.  Ring faces still survive because they contain vertices outside the
    # inner loop.
    removed += _remove_loop_caps_by_plane_containment(obj, bm, front_verts, n, eps=0.05)
    removed += _remove_loop_caps_by_plane_containment(obj, bm, back_verts, n, eps=0.05)
    if removed:
        print(f"[SU PushPull] cleaned through-hole caps: {removed}")
    return removed


def _dissolve_coplanar_artifact_edges(obj, bm, *, prefer_axis=None):
    """No-op in v1.2.5.

    The previous implementation dissolved every manifold edge whose adjacent
    faces were coplanar.  On simple SU Push/Pull results, the vertical edges of
    a rectangle/circle extrusion are exactly such edges, but they are structural
    edges, not artifacts.  Dissolving them destroyed side walls and produced the
    broken cylinder/cube shown in the latest tests.  Until a SketchUp-grade edge
    visibility system exists, geometry safety wins over hiding seams.
    """
    return 0


def _hide_su_default_side_seams(obj, bm, touched_verts, *, push_normal_world=None):
    """Hide local side seams created by default non-Ctrl Push/Pull.

    Earlier builds tried to *dissolve* the seam that SketchUp would not display
    by default.  That can change topology and was the direct cause of the broken
    open shells reported in v1.2.9.  For v1.2.12 we keep the mesh closed and only
    mark the local side-plane seam edges hidden.  This mirrors SU's visible-edge
    behavior without deleting structural edges.
    """
    touched = set(touched_verts or [])
    if not touched:
        return 0

    n = _safe_normal(push_normal_world) if push_normal_world is not None else None
    hidden = 0
    try:
        bm.edges.ensure_lookup_table()
        bm.faces.ensure_lookup_table()
    except Exception:
        pass

    for e in list(bm.edges):
        if not e.is_valid or len(e.link_faces) != 2:
            continue
        if not any(v in touched for v in e.verts):
            continue
        f1, f2 = e.link_faces
        if not f1.is_valid or not f2.is_valid:
            continue

        n1 = _face_normal_world(obj, f1)
        n2 = _face_normal_world(obj, f2)
        if abs(n1.dot(n2)) < 0.999:
            continue

        # Only side-plane seams.  Never hide cap/ring/cylinder segment edges.
        if n is not None and abs(n1.dot(n)) > 0.25:
            continue

        try:
            e.hide_set(True)
            # Also clear common visual edge flags when present.
            try:
                e.smooth = True
            except Exception:
                pass
            hidden += 1
        except Exception:
            pass

    if hidden:
        print(f"[SU PushPull] hidden SU default side seams: {hidden}")
    return hidden




def _dissolve_original_boundary_side_seams(obj, bm, original_edges, *, push_normal_world=None):
    """Dissolve only original side-boundary seams after native extrusion.

    This targets the first failing SU case directly: a cube side is split into
    upper/lower coplanar faces and the lower sub-face is pulled.  Blender's
    region extrusion keeps the old left/right boundary edges as Ctrl-style start
    seams.  In SketchUp default non-Ctrl Push/Pull those seams are not real
    visible edges; the adjacent side patch is one L-shaped face.

    Safety rules:
    - edge must be one of the selected face's original boundary edges;
    - it must still be manifold with exactly two adjacent faces;
    - those two faces must now be coplanar;
    - the face normal must be roughly perpendicular to the push direction, so
      caps, offset rings and through-hole rings are never dissolved.
    """
    edges = [e for e in (original_edges or []) if e is not None and getattr(e, 'is_valid', False)]
    if not edges:
        return 0
    n = _safe_normal(push_normal_world) if push_normal_world is not None else None
    removed = 0
    try:
        bm.verts.ensure_lookup_table(); bm.edges.ensure_lookup_table(); bm.faces.ensure_lookup_table()
    except Exception:
        pass

    for e in list(edges):
        if not e.is_valid or len(e.link_faces) != 2:
            continue
        f1, f2 = e.link_faces
        if not f1.is_valid or not f2.is_valid:
            continue
        if not _is_coplanar_world(obj, f1, f2):
            continue
        if n is not None:
            fn = _face_normal_world(obj, f1)
            if abs(fn.dot(n)) > 0.20:
                continue
        try:
            bmesh.ops.dissolve_edges(bm, edges=[e], use_verts=False)
            removed += 1
            try:
                bm.verts.ensure_lookup_table(); bm.edges.ensure_lookup_table(); bm.faces.ensure_lookup_table()
            except Exception:
                pass
        except Exception:
            # If native dissolve refuses the topology, leave it for the existing
            # local n-gon rebuild / hide fallback.  Never force-delete here.
            pass

    if removed:
        print(f"[SU PushPull] dissolved original boundary side seams: {removed}")
    return removed


def _native_dissolve_local_coplanar_side_edges(obj, bm, touched_verts, *, push_normal_world=None):
    """Very narrow local dissolve fallback for SU default side seams."""
    touched = set(touched_verts or [])
    if not touched:
        return 0
    n = _safe_normal(push_normal_world) if push_normal_world is not None else None
    try:
        bm.verts.ensure_lookup_table(); bm.edges.ensure_lookup_table(); bm.faces.ensure_lookup_table()
    except Exception:
        pass
    candidates = []
    for e in list(bm.edges):
        if not e.is_valid or len(e.link_faces) != 2:
            continue
        if not any(v in touched for v in e.verts):
            continue
        f1, f2 = e.link_faces
        if not f1.is_valid or not f2.is_valid:
            continue
        if not _is_coplanar_world(obj, f1, f2):
            continue
        if n is not None:
            fn = _face_normal_world(obj, f1)
            if abs(fn.dot(n)) > 0.20:
                continue
        candidates.append(e)
    removed = 0
    for e in candidates:
        if not e.is_valid:
            continue
        try:
            bmesh.ops.dissolve_edges(bm, edges=[e], use_verts=False)
            removed += 1
            try:
                bm.verts.ensure_lookup_table(); bm.edges.ensure_lookup_table(); bm.faces.ensure_lookup_table()
            except Exception:
                pass
        except Exception:
            pass
    if removed:
        print(f"[SU PushPull] dissolved local coplanar side seams: {removed}")
    return removed

def _dissolve_su_default_side_seams(obj, bm, touched_verts, *, push_normal_world=None):
    """Compatibility wrapper for SU default non-Ctrl side seam cleanup.

    v1.2.21 tries native BMesh dissolve first, but only for local coplanar side
    seams.  If Blender refuses the dissolve, fall back to n-gon rebuild and then
    hide-edge visual fallback.  This avoids the destructive global dissolve that
    broke cylinders/boxes in earlier builds.
    """
    dissolved = _native_dissolve_local_coplanar_side_edges(
        obj, bm, touched_verts, push_normal_world=push_normal_world
    )
    if dissolved:
        return dissolved
    merged = _merge_local_coplanar_side_seams(obj, bm, touched_verts, push_normal_world=push_normal_world)
    if merged:
        return merged
    return _hide_su_default_side_seams(obj, bm, touched_verts, push_normal_world=push_normal_world)


def _translate_shell_face_inplace(obj, bm, face, distance, normal_world):
    """Move an exposed shell face by translating its existing vertices.

    This path is used only for inward shell-face pushes on an existing solid.
    It restores the visible operation that v1.2.10 lost, then performs a narrow
    local side-seam cleanup so Blender's triangular repair edges do not remain
    visible as SU Ctrl-style seams.
    """
    if abs(distance) < MIN_DISTANCE:
        return True
    offset_local = obj.matrix_world.inverted().to_3x3() @ (_safe_normal(normal_world) * distance)
    moved = list(face.verts)
    for v in moved:
        v.co += offset_local
    _dissolve_shell_move_triangle_diagonals(obj, bm, moved, normal_world=normal_world)
    _dissolve_su_default_side_seams(obj, bm, moved, push_normal_world=normal_world)
    return True


def _dissolve_shell_move_triangle_diagonals(obj, bm, moved_verts, *, normal_world=None):
    """Remove only harmless coplanar triangle diagonals created by shell moves.

    This is intentionally much narrower than the old global coplanar dissolve:
    - edge must be shared by exactly two triangular faces;
    - the two triangles must be nearly coplanar;
    - their union must be exactly four vertices, so dissolving makes one quad;
    - at least one vertex must belong to the moved face, so unrelated mesh
      structure, cylinder segments and offset rings are left untouched.

    The v1.2.7 shell-face translation fixes the user's rectangle/triangle hole
    cases, but on a split cube side Blender can leave visible triangular side
    diagonals.  Those diagonals are display/topology artifacts, not SU semantic
    edges, so this post-pass hides them without reverting to the destructive
    v1.2.4 dissolve behavior.
    """
    moved = set(moved_verts or [])
    if not moved:
        return 0

    try:
        bm.faces.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
    except Exception:
        pass

    candidates = []
    for e in list(bm.edges):
        if not e.is_valid or len(e.link_faces) != 2:
            continue
        f1, f2 = e.link_faces
        if not f1.is_valid or not f2.is_valid:
            continue
        if len(f1.verts) != 3 or len(f2.verts) != 3:
            continue
        if not any(v in moved for v in e.verts):
            # only clean diagonals attached to the face we just moved
            continue
        union = set(f1.verts) | set(f2.verts)
        if len(union) != 4:
            continue
        n1 = _face_normal_world(obj, f1)
        n2 = _face_normal_world(obj, f2)
        if abs(n1.dot(n2)) < 0.999:
            continue
        # Do not dissolve an edge if both endpoints are on the moved cap.  That
        # would remove real edges of the pushed face itself.  Side diagonals have
        # one moved endpoint and one stationary endpoint in the usual cube split
        # case, or at least are not wholly contained in the moved loop.
        if all(v in moved for v in e.verts):
            continue
        candidates.append(e)

    if not candidates:
        return 0

    removed = 0
    for e in candidates:
        if not e.is_valid:
            continue
        try:
            e.hide_set(True)
            removed += 1
        except Exception:
            pass

    if removed:
        print(f"[SU PushPull] hidden shell-move triangle diagonals: {removed}")
    return removed


def _new_face_safe(bm, verts):
    clean = []
    for v in verts:
        if not clean or clean[-1] != v:
            clean.append(v)

    if len(clean) > 1 and clean[0] == clean[-1]:
        clean.pop()

    if len(clean) < 3:
        return None

    try:
        return bm.faces.new(clean)
    except ValueError:
        try:
            return bm.faces.new(list(reversed(clean)))
        except ValueError:
            return None


def _new_face_tri_fallback(bm, verts):
    """
    创建面，失败时：
    - 四边形拆两个三角；
    - 多边形扇形三角化。
    返回创建的面数量。
    """
    f = _new_face_safe(bm, verts)
    if f:
        return 1

    verts = list(verts)
    if len(verts) < 3:
        return 0

    made = 0

    if len(verts) == 4:
        tris = [
            [verts[0], verts[1], verts[2]],
            [verts[0], verts[2], verts[3]],
        ]
    else:
        tris = []
        for i in range(1, len(verts) - 1):
            tris.append([verts[0], verts[i], verts[i + 1]])

    for tri in tris:
        if _new_face_safe(bm, tri):
            made += 1

    return made




def _boundary_loop_for_face_group(faces):
    """Return an ordered outer boundary loop for a small coplanar face group.

    This is used as a safer replacement for seam dissolve.  Blender's dissolve
    may delete structural edges and open the solid; rebuilding the two coplanar
    side faces as one n-gon removes only the visual seam while keeping the side
    surface closed.
    """
    faces = [f for f in faces if f and f.is_valid]
    if len(faces) < 2:
        return None

    edge_counts = {}
    edge_refs = {}
    for f in faces:
        for e in f.edges:
            key = frozenset(e.verts)
            edge_counts[key] = edge_counts.get(key, 0) + 1
            edge_refs[key] = e

    boundary_edges = [edge_refs[k] for k, c in edge_counts.items() if c == 1]
    if len(boundary_edges) < 3:
        return None

    adj = {}
    for e in boundary_edges:
        a, b = e.verts
        adj.setdefault(a, []).append(b)
        adj.setdefault(b, []).append(a)

    if any(len(ns) != 2 for ns in adj.values()):
        return None

    start = next(iter(adj.keys()))
    loop = [start]
    prev = None
    cur = start
    for _ in range(len(boundary_edges) + 2):
        nbs = adj.get(cur, [])
        nxt = nbs[0] if nbs[0] is not prev else nbs[1]
        if nxt is start:
            break
        if nxt in loop:
            return None
        loop.append(nxt)
        prev, cur = cur, nxt

    if len(loop) != len(adj):
        return None
    return loop


def _merge_two_coplanar_faces_as_ngon(obj, bm, f1, f2):
    """Merge two coplanar adjacent faces by rebuilding their outer boundary.

    Unlike bmesh dissolve, this is intentionally tiny and transactional: if the
    merged n-gon cannot be created, the two original faces are restored.
    """
    if not f1 or not f2 or not f1.is_valid or not f2.is_valid:
        return False
    if not _is_coplanar_world(obj, f1, f2):
        return False

    loop = _boundary_loop_for_face_group([f1, f2])
    if not loop or len(loop) < 3:
        return False

    old1 = list(f1.verts)
    old2 = list(f2.verts)
    n1 = f1.normal.copy()
    n2 = f2.normal.copy()
    target_normal = (n1 + n2)
    if target_normal.length < EPS:
        target_normal = n1

    try:
        bm.faces.remove(f1)
        bm.faces.remove(f2)
    except Exception:
        return False

    nf = _create_oriented_face(bm, loop, target_normal)
    if nf:
        return True

    # Restore if BMesh rejected the n-gon.
    _create_oriented_face(bm, old1, n1)
    _create_oriented_face(bm, old2, n2)
    return False


def _merge_local_coplanar_side_seams(obj, bm, touched_verts, *, push_normal_world=None):
    """Remove SU-default side seams by merging only adjacent coplanar side faces.

    The seam reported by the user after pulling the lower half of a split cube
    is not a real SU edge unless Ctrl/copy-push is active.  Hiding the edge is
    not enough in Blender solid view, while broad dissolve breaks cylinders and
    free faces.  This pass only considers manifold edges:
    - near vertices touched by the current Push/Pull;
    - between two nearly coplanar side faces;
    - whose side normal is not the push cap normal.
    It merges the two faces into one n-gon, preserving closed geometry.
    """
    touched = set(touched_verts or [])
    if not touched:
        return 0

    n = _safe_normal(push_normal_world) if push_normal_world is not None else None
    merged = 0
    # Merge iteratively.  A side wall can be split into more than two coplanar
    # pieces after repeated Push/Pull operations; collecting all candidates once
    # leaves stale BMFace references after the first merge.  Iteration lets the
    # newly created n-gon absorb the next coplanar patch without touching caps,
    # ring boundaries or cylinder segment edges.
    for _pass in range(8):
        try:
            bm.verts.ensure_lookup_table()
            bm.edges.ensure_lookup_table()
            bm.faces.ensure_lookup_table()
        except Exception:
            pass

        best_pair = None
        for e in list(bm.edges):
            if not e.is_valid or len(e.link_faces) != 2:
                continue
            if not any(v in touched for v in e.verts):
                continue
            f1, f2 = e.link_faces
            if not f1.is_valid or not f2.is_valid:
                continue
            if not _is_coplanar_world(obj, f1, f2):
                continue
            if n is not None:
                fn = _face_normal_world(obj, f1)
                # Never merge cap/ring faces parallel to the pushed face.
                if abs(fn.dot(n)) > 0.25:
                    continue
            best_pair = (f1, f2)
            break

        if best_pair is None:
            break
        if _merge_two_coplanar_faces_as_ngon(obj, bm, best_pair[0], best_pair[1]):
            merged += 1
            continue
        break

    if merged:
        print(f"[SU PushPull] merged local SU side seams: {merged}")
    return merged



# ---------------------------------------------------------------------------
# 推拉类型判断
# ---------------------------------------------------------------------------

def _has_coplanar_neighbors(face, obj):
    for e in face.edges:
        for linked in e.link_faces:
            if linked == face:
                continue
            if _is_coplanar_world(obj, face, linked):
                return True
    return False


def _is_free_single_face(face):
    return all(len(e.link_faces) <= 1 for e in face.edges)


def _is_whole_shell_face(face, obj):
    if _is_free_single_face(face):
        return False
    if _has_coplanar_neighbors(face, obj):
        return False
    return True


def _is_mirrored_split_shell_outward(face, obj, normal_world, distance):
    """Detect the model-2 mirrored split-side pull.

    After an upper split panel is pushed inward, Blender can expose the lower
    panel as a shell face whose stored normal points into the solid.  The user
    is still pulling the panel outward, so the router normalizes the execution
    vector to the visual outside direction.  In this situation the face normal
    and execution normal are opposite.  CSG uses the repaired face footprint and
    creates large diagonal panels; the stable SU-like operation is a local
    region extrusion with the original cap removed.
    """
    if not face or not face.is_valid or distance <= 0.0:
        return False
    try:
        if _has_coplanar_neighbors(face, obj):
            return False
        n_face = _face_normal_world(obj, face)
        n_exec = _safe_normal(normal_world)
        if n_face.dot(n_exec) > -0.65:
            return False
        return _has_complex_adjacent_topology(face, obj)
    except Exception:
        return False




def _has_complex_adjacent_topology(face, obj=None):
    """Return True when a face is no longer a clean outer shell panel.

    A split cube side after the lower half has been pulled leaves the upper
    rectangle with side neighbours that are L-shaped/n-gon repair faces.  If we
    treat that upper rectangle as a whole shell face and simply translate its
    vertices, those complex neighbours become non-planar and Blender displays
    the unwanted diagonal/triangular side panels reported in bug20-v1.2.14.

    SketchUp's default operation in this context is closer to a local
    push/pull cut/extrusion, not a whole-panel move.  This predicate keeps the
    shell-move path only for truly simple manifold panels.
    """
    if not face or not face.is_valid:
        return True
    for e in face.edges:
        linked = [f for f in e.link_faces if f is not face and f.is_valid]
        if len(linked) != 1:
            return True
        lf = linked[0]
        # Clean cube-like shell faces are normally surrounded by quads.  More
        # than four vertices means a previous local push/pull has already
        # changed that neighbour into a compound side face, and vertex-only
        # translation would triangulate it visually.
        if len(lf.verts) > 4:
            return True
        # Adjacent triangles at this stage are usually repair/diagonal faces,
        # not original SU shell panels.  Avoid moving shared vertices through
        # them.
        if len(lf.verts) == 3:
            return True
    return False


def _linked_face_stays_planar_after_selected_move(obj, selected_face, linked_face, normal_world, distance):
    """Return True if shell-face translation will keep one neighbour planar.

    SU default Push/Pull moves an exposed face and stretches adjacent faces.
    In Blender this is safe only when every neighbouring polygon remains a
    single plane after the selected edge/vertices are moved.  Split-side
    sequences can leave L-shaped or n-gon neighbours; some are perfectly valid
    stretch panels, others would become twisted quads/n-gons and show diagonal
    artifacts.  This dry-run is a small geometric guard before we choose the
    fast vertex-translation path.
    """
    if not linked_face or not linked_face.is_valid:
        return False
    try:
        selected = set(selected_face.verts)
        dist = float(distance) if distance is not None else 1.0
        if abs(dist) < MIN_DISTANCE:
            dist = 1.0
        offset_local = obj.matrix_world.inverted().to_3x3() @ (_safe_normal(normal_world) * dist)
        pts = [(v.co + offset_local) if v in selected else v.co.copy() for v in linked_face.verts]
    except Exception:
        return False

    if len(pts) <= 3:
        return True

    p0 = pts[0]
    plane_n = None
    for i in range(1, len(pts) - 1):
        n = (pts[i] - p0).cross(pts[i + 1] - p0)
        if n.length > EPS:
            plane_n = n.normalized()
            break
    if plane_n is None:
        return False

    # Scale tolerance with the neighbour size, so meter-sized modelling is not
    # punished by sub-millimeter floating point noise while real twisted faces
    # are rejected.
    max_span = 0.0
    for p in pts:
        max_span = max(max_span, (p - p0).length)
    tol = max(0.002, max_span * 0.0025)
    for p in pts:
        if abs((p - p0).dot(plane_n)) > tol:
            return False
    return True


def _can_translate_shell_face_along_normal(face, obj=None, normal_world=None, distance=None):
    """Conservative SketchUp shell-face translation guard.

    Whole exposed shell faces should stretch their neighbouring side panels, but
    split-face Push/Pull must not degrade into twisted Blender polygons.  In
    addition to the older normal checks, v1.5.11 performs a dry-run planarity
    test for every adjacent face.  If any neighbour would become non-planar, we
    decline the direct move and fall back to the topology stretch/extrude path.
    """
    if not face or not face.is_valid:
        return False
    if _is_free_single_face(face):
        return False
    if _has_coplanar_neighbors(face, obj):
        return False

    n = _safe_normal(normal_world) if normal_world is not None else (_face_normal_world(obj, face) if obj is not None else face.normal.normalized())
    for e in face.edges:
        linked = [f for f in e.link_faces if f is not face and f.is_valid]
        if len(linked) != 1:
            return False
        lf = linked[0]
        try:
            fn = _face_normal_world(obj, lf) if obj is not None else lf.normal.normalized()
        except Exception:
            return False
        # Adjacent cap-like or coplanar faces should not be stretched by a shell
        # move. True side faces have normals close to perpendicular to the push
        # normal.  A small allowance handles SU-imported/Boolean-cleaned meshes.
        if abs(fn.dot(n)) > 0.12:
            return False
        if obj is not None and not _linked_face_stays_planar_after_selected_move(obj, face, lf, n, distance):
            return False
    return True


def _has_ambiguous_shell_boundary(face):
    """Detect shell faces that should be treated as SU subfaces, not moved.

    After a larger face has been split and one half has already been
    push/pulled, the remaining coplanar half can lose its coplanar neighbor and
    look like a normal shell face.  Moving it as a whole face creates the
    unwanted diagonal/triangular repair faces seen in the v1.2.2 cube-side test.
    A non-manifold or otherwise ambiguous boundary is a strong signal that this
    face belongs to a previous local push/pull operation, so inward pushes should
    create a recessed extrusion instead of translating the shell face.
    """
    for e in face.edges:
        if len(e.link_faces) != 2:
            return True
    return False


# ---------------------------------------------------------------------------
# 背面检测 / 洞口构建
# ---------------------------------------------------------------------------

def _find_back_face_for_through(obj, bm, src_face, normal_world, travel_distance_abs):
    src_center = _face_center_world(obj, src_face)
    n = _safe_normal(normal_world)

    best_face = None
    best_dist = None

    for f in bm.faces:
        if f == src_face:
            continue

        fn = _face_normal_world(obj, f)
        if fn.dot(n) > -0.55:
            continue

        fc = _face_center_world(obj, f)
        dist = (src_center - fc).dot(n)
        if dist <= 0.001:
            continue

        if travel_distance_abs + THROUGH_EPS < dist:
            continue

        verts_w = _face_world_verts(obj, f)
        u, v, _ = _make_basis(fn)
        poly2 = [_to_2d(p, fc, u, v) for p in verts_w]
        hit_center = src_center - n * dist
        hit2 = _to_2d(hit_center, fc, u, v)

        if not _point_in_poly(hit2, poly2, eps=0.03):
            continue

        # v1.2.2 safety: the projected source loop must fit inside the target
        # back face, not merely its center.  Center-only tests can pick an
        # unrelated/back face when a subface overlaps a boundary, producing
        # broken side walls or partial holes.
        src_projected_inside = True
        for src_v in src_face.verts:
            projected = (obj.matrix_world @ src_v.co) - n * dist
            projected2 = _to_2d(projected, fc, u, v)
            if not _point_in_poly(projected2, poly2, eps=0.04):
                src_projected_inside = False
                break

        if not src_projected_inside:
            continue

        if best_dist is None or dist < best_dist:
            best_dist = dist
            best_face = f

    return best_face, best_dist




def _sort_loop_by_angle(obj, verts, origin, u, v, normal=None):
    pts2 = [_to_2d(obj.matrix_world @ vv.co, origin, u, v) for vv in verts]
    c = sum(pts2, Vector((0, 0))) / len(pts2)
    order = sorted(range(len(pts2)), key=lambda i: math.atan2((pts2[i] - c).y, (pts2[i] - c).x))
    out = [verts[i] for i in order]
    out2 = [pts2[i] for i in order]
    if _signed_area(out2) < 0:
        out.reverse()
        out2.reverse()
    return out, out2


def _rotate_loop_to_best_match(outer2, inner, inner2):
    """Rotate inner loop so matching-index quads are as short as possible."""
    n = len(inner)
    if n == 0 or len(outer2) != n:
        return inner, inner2
    best_shift = 0
    best_score = None
    for shift in range(n):
        score = 0.0
        for i in range(n):
            score += (outer2[i] - inner2[(i + shift) % n]).length_squared
        if best_score is None or score < best_score:
            best_score = score
            best_shift = shift
    return ([inner[(i + best_shift) % n] for i in range(n)],
            [inner2[(i + best_shift) % n] for i in range(n)])


def _create_equal_count_ring_quads_if_possible(bm, obj, back_face, back_loop_verts):
    """Create clean annular/offset ring quads when outer/inner counts match.

    This fixes the triangular and circular offset-through-hole cases: after a
    triangle/circle is extruded, an inward offset produces an inner loop with the
    same vertex count as the outer bottom face.  Tessellating that ring creates
    distracting bottom wiring, while one quad per segment matches SketchUp's
    clean offset-loop topology.
    """
    if len(back_face.verts) < 3 or len(back_face.verts) != len(back_loop_verts):
        return False

    back_normal = _face_normal_world(obj, back_face)
    back_center = _face_center_world(obj, back_face)
    u, v, _ = _make_basis(back_normal)

    outer, outer2 = _sort_loop_by_angle(obj, list(back_face.verts), back_center, u, v)
    inner, inner2 = _sort_loop_by_angle(obj, list(back_loop_verts), back_center, u, v)

    for p2 in inner2:
        if not _point_in_poly(p2, outer2, eps=0.035):
            return False

    inner, inner2 = _rotate_loop_to_best_match(outer2, inner, inner2)

    try:
        bm.faces.remove(back_face)
    except ReferenceError:
        return False

    made = 0
    n = len(outer)
    for i in range(n):
        o0 = outer[i]
        o1 = outer[(i + 1) % n]
        i1 = inner[(i + 1) % n]
        i0 = inner[i]
        made += _new_face_tri_fallback(bm, [o0, o1, i1, i0])

    return made >= n


def _create_rectangular_ring_quads_if_possible(bm, obj, back_face, back_loop_verts):
    """
    v1.1.2：矩形/四边形贯穿开洞专用底面重建。

    Blender/BMesh 不支持一个 face 同时拥有外环+内环。旧版使用扇形三角化重建背面，
    会在矩形挖洞场景中产生大量可见对角线。这里在“外环 4 点 + 内环 4 点”的常见 SU
    场景下，改为 4 个四边形环带面，减少底面乱线，更接近 SketchUp 偏移后推拉挖洞的布线。
    """
    if len(back_face.verts) != 4 or len(back_loop_verts) != 4:
        return False

    back_normal = _face_normal_world(obj, back_face)
    back_center = _face_center_world(obj, back_face)
    u, v, _ = _make_basis(back_normal)

    def sort_loop(verts):
        pts2 = [_to_2d(obj.matrix_world @ vv.co, back_center, u, v) for vv in verts]
        c = sum(pts2, Vector((0, 0))) / len(pts2)
        order = sorted(range(len(pts2)), key=lambda i: math.atan2((pts2[i] - c).y, (pts2[i] - c).x))
        out = [verts[i] for i in order]
        out2 = [pts2[i] for i in order]
        if _signed_area(out2) < 0:
            out.reverse()
            out2.reverse()
        return out, out2

    outer, outer2 = sort_loop(list(back_face.verts))
    inner, inner2 = sort_loop(list(back_loop_verts))

    # 内环方向需要与外环相反，才能让环带面的法线更稳定。
    # 但创建每个 quad 时使用 outer[i] -> outer[i+1] -> inner[i+1] -> inner[i]，
    # BMesh 通常可自动按顶点顺序形成正确环带。
    try:
        bm.faces.remove(back_face)
    except ReferenceError:
        return False

    made = 0
    for i in range(4):
        o0 = outer[i]
        o1 = outer[(i + 1) % 4]
        i1 = inner[(i + 1) % 4]
        i0 = inner[i]
        made += _new_face_tri_fallback(bm, [o0, o1, i1, i0])

    return made >= 4


def _create_back_ring_tessellated(bm, obj, back_face, back_loop_verts):
    """
    在背面切出内环洞口：
    - 优先使用四边形环带重建矩形洞口，避免底面出现扇形三角乱线；
    - 非四边形场景再回退到外环 + 内环三角化；
    - 不生成内环 cap。
    """
    if len(back_face.verts) < 3 or len(back_loop_verts) < 3:
        return False

    if _create_equal_count_ring_quads_if_possible(bm, obj, back_face, back_loop_verts):
        return True

    if _create_rectangular_ring_quads_if_possible(bm, obj, back_face, back_loop_verts):
        return True

    back_normal = _face_normal_world(obj, back_face)
    back_center = _face_center_world(obj, back_face)
    u, v, _ = _make_basis(back_normal)

    outer = list(back_face.verts)
    outer2 = [_to_2d(obj.matrix_world @ vv.co, back_center, u, v) for vv in outer]

    # 外环按角度排序为 CCW
    c = sum(outer2, Vector((0, 0))) / len(outer2)
    order = sorted(range(len(outer2)), key=lambda i: math.atan2((outer2[i] - c).y, (outer2[i] - c).x))
    outer = [outer[i] for i in order]
    outer2 = [outer2[i] for i in order]

    if _signed_area(outer2) < 0:
        outer.reverse()
        outer2.reverse()

    inner = list(back_loop_verts)
    inner2 = [_to_2d(obj.matrix_world @ vv.co, back_center, u, v) for vv in inner]

    for p2 in inner2:
        if not _point_in_poly(p2, outer2, eps=0.035):
            return False

    # hole 用反方向
    if _signed_area(inner2) > 0:
        inner_hole = list(reversed(inner))
        inner2_hole = list(reversed(inner2))
    else:
        inner_hole = inner[:]
        inner2_hole = inner2[:]

    outer3 = [_from_2d(p, back_center, u, v) for p in outer2]
    inner3 = [_from_2d(p, back_center, u, v) for p in inner2_hole]

    try:
        tris = tessellate_polygon([outer3, inner3])
    except Exception as e:
        print(f"[SU PushPull] back ring tessellate failed: {e}")
        return False

    all_verts = outer + inner_hole
    all_2d = outer2 + inner2_hole

    try:
        bm.faces.remove(back_face)
    except ReferenceError:
        return False

    made = 0
    for tri in tris:
        if len(tri) != 3:
            continue

        pts2 = [all_2d[i] for i in tri]
        cen = sum(pts2, Vector((0, 0))) / 3.0

        # 洞内 cap 不创建
        if _point_in_poly(cen, inner2, eps=1e-7):
            continue

        if not _point_in_poly(cen, outer2, eps=1e-7):
            continue

        if _new_face_safe(bm, [all_verts[i] for i in tri]):
            made += 1

    return made > 0


def _edge_key(v1, v2):
    return tuple(sorted((v1.index, v2.index)))


def _ensure_indices(bm):
    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()
    bm.faces.ensure_lookup_table()
    for i, v in enumerate(bm.verts):
        v.index = i
    for i, e in enumerate(bm.edges):
        e.index = i
    for i, f in enumerate(bm.faces):
        f.index = i


def _cap_missing_wall_boundaries(bm, front_verts, back_verts):
    """
    贯穿洞壁兜底：
    如果某个 front_i/front_next/back_next/back_i 没生成面，
    这里强制补一次。

    返回补面的数量。
    """
    _ensure_indices(bm)
    count = len(front_verts)
    made = 0

    for i in range(count):
        f0 = front_verts[i]
        f1 = front_verts[(i + 1) % count]
        b1 = back_verts[(i + 1) % count]
        b0 = back_verts[i]

        # 检查这 4 个点是否已经有面完全覆盖
        target_set = {f0, f1, b1, b0}
        exists = False
        for face in bm.faces:
            fs = set(face.verts)
            if target_set.issubset(fs):
                exists = True
                break

        if exists:
            continue

        made += _new_face_tri_fallback(bm, [f0, f1, b1, b0])

    return made


def _through_push_to_back(obj, bm, src_face, back_face, back_dist, normal_world):
    """
    子面贯穿：
    1. 删除前 cap；
    2. 背面切洞；
    3. 生成洞壁；
    4. 检查并补齐漏掉的洞壁。
    """
    if len(src_face.verts) < 3:
        return False

    inv = obj.matrix_world.inverted()
    n = _safe_normal(normal_world)

    front_verts = list(src_face.verts)
    front_world = [obj.matrix_world @ v.co for v in front_verts]

    # 背环严格按前环同序创建
    back_world = [p - n * back_dist for p in front_world]
    back_verts = [bm.verts.new(inv @ p) for p in back_world]

    # Rebuild the back face first.  If this fails we keep the original front
    # face instead of leaving a half-open broken mesh.  v1.2.4 removed the
    # selected face before proving the back ring could be created, which made
    # failed through-hole attempts visibly destructive.
    if not _create_back_ring_tessellated(bm, obj, back_face, back_verts):
        for v in back_verts:
            try:
                bm.verts.remove(v)
            except Exception:
                pass
        return False

    try:
        bm.faces.remove(src_face)
    except ReferenceError:
        return False

    # Strictly clear only exact caps made from the front/back loop vertices.
    # This guarantees that the hole is open while preserving ring and wall faces.
    _remove_exact_loop_caps(bm, front_verts, back_verts)

    count = len(front_verts)
    made_walls = 0

    for i in range(count):
        f0 = front_verts[i]
        f1 = front_verts[(i + 1) % count]
        b1 = back_verts[(i + 1) % count]
        b0 = back_verts[i]

        made = _new_face_tri_fallback(bm, [f0, f1, b1, b0])
        if made > 0:
            made_walls += 1

    # 关键兜底：再次检查每一侧洞壁是否真的存在
    patched = _cap_missing_wall_boundaries(bm, front_verts, back_verts)

    if patched:
        print(f"[SU PushPull] patched missing wall faces: {patched}")

    # v1.2.6: 最后清掉前后洞口内部 cap。支持精确 cap 和三角化 cap，
    # 避免矩形/三角形贯穿后洞底仍然被盖住。
    _cleanup_through_hole_caps(obj, bm, front_verts, back_verts, normal_world, back_dist)
    _dissolve_coplanar_artifact_edges(obj, bm, prefer_axis=normal_world)

    return made_walls + patched >= count


# ---------------------------------------------------------------------------
# 普通推拉
# ---------------------------------------------------------------------------

def _move_whole_shell_face(obj, bm, face, distance, normal_world):
    # v1.2.11: inward shell-face push must visibly move the face.  v1.2.10
    # routed this through the stretch core and could appear to do nothing on the
    # user's split-cube upper face.  Use direct shell translation plus the narrow
    # local seam cleanup above.
    return _translate_shell_face_inplace(obj, bm, face, distance, normal_world)


def _create_oriented_face(bm, verts, target_normal=None):
    """Create a face and keep its normal close to target_normal when possible."""
    f = _new_face_safe(bm, verts)
    if f and target_normal is not None:
        try:
            if f.normal.dot(target_normal) < 0:
                bmesh.ops.reverse_faces(bm, faces=[f])
        except Exception:
            pass
    return f

def _find_or_create_vert_near_world(obj, bm, world_pos, *, tol=0.01):
    """Return an existing vertex close to ``world_pos`` or create one.

    Used by the rect-normalized Push/Pull path.  Reusing corner vertices when
    possible keeps the new local extrusion welded to the surrounding SU-style
    shell instead of leaving a separate prism floating on top of the old face.
    """
    try:
        mw = obj.matrix_world
        best = None
        best_d2 = None
        tol2 = float(tol) * float(tol)
        for v in bm.verts:
            if not v.is_valid:
                continue
            d2 = (mw @ v.co - world_pos).length_squared
            if d2 <= tol2 and (best_d2 is None or d2 < best_d2):
                best = v
                best_d2 = d2
        if best is not None:
            return best
        return bm.verts.new(obj.matrix_world.inverted() @ world_pos)
    except Exception:
        return bm.verts.new(obj.matrix_world.inverted() @ world_pos)


def _rectangular_region_pushpull_like_su(obj, bm, face, distance, normal_world, *, reason=""):
    """Push/Pull a dirty split-side face by its clean rectangular envelope.

    The inward-first split cube exposes a lower face whose BMesh footprint can
    contain repaired/diagonal vertices from the previous upper recess.  Native
    region extrusion or CSG faithfully extrudes that dirty footprint, producing
    the oversized diagonal panels shown in model 2.  SketchUp behaves more
    semantically here: the user clicked the lower rectangular half of the split
    side, so the operation should use the rectangular face region, not every
    repair vertex in the current Blender polygon.

    This builder projects the selected face to its push plane, rebuilds a clean
    four-corner region from its 2D bounds, removes the selected start cap, then
    creates one moved cap and four connector walls.  It is intentionally used
    only by narrowly routed split-side cases, not by arbitrary abstract faces.
    """
    if not face or not face.is_valid or abs(distance) < MIN_DISTANCE:
        return False
    try:
        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        bm.faces.ensure_lookup_table()
    except Exception:
        pass

    try:
        n = _safe_normal(normal_world)
        verts = [v for v in face.verts if v.is_valid]
        if len(verts) < 3:
            return False
        origin = _face_center_world(obj, face)
        u, v_axis, n = _make_basis(n)
        pts = [_to_2d(obj.matrix_world @ vv.co, origin, u, v_axis) for vv in verts]
        min_x = min(p.x for p in pts)
        max_x = max(p.x for p in pts)
        min_y = min(p.y for p in pts)
        max_y = max(p.y for p in pts)
        if (max_x - min_x) < 0.01 or (max_y - min_y) < 0.01:
            return False

        rect2 = [
            Vector((min_x, min_y)),
            Vector((max_x, min_y)),
            Vector((max_x, max_y)),
            Vector((min_x, max_y)),
        ]
        # Keep the old loop orientation compatible with the requested push
        # normal so the moved cap and wall normals are easy to orient.
        rect3 = [_from_2d(p2, origin, u, v_axis) for p2 in rect2]
        test_n = (rect3[1] - rect3[0]).cross(rect3[2] - rect3[1])
        if test_n.length > EPS and test_n.normalized().dot(n) < 0:
            rect3.reverse()

        old = [_find_or_create_vert_near_world(obj, bm, p3, tol=0.015) for p3 in rect3]
        offset_world = n * float(distance)
        new = [bm.verts.new(obj.matrix_world.inverted() @ (p3 + offset_world)) for p3 in rect3]

        # Remove only the selected cap.  Adjacent shell/recess faces remain as
        # context; coincident side edges can be dissolved by the local SU seam
        # cleanup below.
        try:
            if face.is_valid:
                bm.faces.remove(face)
        except Exception:
            pass

        _create_oriented_face(bm, new, n)
        for i in range(4):
            o0 = old[i]
            o1 = old[(i + 1) % 4]
            n1 = new[(i + 1) % 4]
            n0 = new[i]
            wall = _create_oriented_face(bm, [o0, o1, n1, n0], None)
            if wall:
                try:
                    wall.normal_update()
                except Exception:
                    pass
            else:
                _new_face_tri_fallback(bm, [o0, o1, n1, n0])

        try:
            bm.normal_update()
        except Exception:
            pass
        try:
            _dissolve_su_default_side_seams(obj, bm, old + new, push_normal_world=normal_world)
        except Exception:
            pass
        print(f"[SU PushPull] V12.38 clean rectangular split-region push | distance={distance:.6f} {reason}")
        return True
    except Exception as exc:
        print(f"[SU PushPull] rectangular split-region push failed: {exc}")
        return False



def _stretch_face_like_su(obj, bm, face, distance, normal_world):
    """Default SketchUp-style Push/Pull without Ctrl/Copy.

    The older extrude path always added a side wall around every selected edge.
    On a split cube side that creates two overlapping descriptions of the same
    side surface: the old cube side face plus a newly extruded side wall.  Later
    dissolve attempts either left triangular artifacts or destroyed the solid.

    SU's default behavior is different: adjacent non-coplanar faces are
    *stretched* to the moved face, while only edges touching coplanar neighbours
    keep a connector wall/step.  Ctrl push-pull would keep the start face and all
    new walls; this helper implements the default non-Ctrl behavior.
    """
    if abs(distance) < MIN_DISTANCE:
        return True

    old = list(face.verts)
    old_set = set(old)
    # Capture the source cap normal before deleting/rebuilding faces. Accessing
    # face.normal after bm.faces.remove(face) raises in Blender and silently
    # kicked the topology route down to the CSG fallback in the inward-first
    # split-cube sequence.  That fallback is the source of the remaining ghost
    # panel in model 2.
    source_face_normal = face.normal.copy()
    offset_local = obj.matrix_world.inverted().to_3x3() @ (_safe_normal(normal_world) * distance)
    new = [bm.verts.new(v.co + offset_local) for v in old]
    vmap = {old[i]: new[i] for i in range(len(old))}

    # Capture relationships before removing any face.
    linked_infos = []
    wall_edges = []
    for i, e in enumerate(list(face.edges)):
        o0 = old[i]
        o1 = old[(i + 1) % len(old)]
        linked = [lf for lf in e.link_faces if lf is not face and lf.is_valid]
        has_coplanar = False
        has_noncoplanar = False
        for lf in linked:
            if _is_coplanar_world(obj, face, lf):
                has_coplanar = True
            else:
                has_noncoplanar = True
                if lf not in [info[0] for info in linked_infos]:
                    linked_infos.append((lf, list(lf.verts), lf.normal.copy()))
        # No linked face: free boundary needs a wall.  Coplanar neighbour: this
        # is the SketchUp step/recess boundary and must keep a wall.  Pure
        # non-coplanar boundaries are handled by rebuilding/stretching the
        # adjacent face, so adding another wall would create the visible tunnel.
        if (not linked) or has_coplanar or (not has_noncoplanar):
            wall_edges.append((o0, o1, vmap[o1], vmap[o0]))

    # Remove source cap and the adjacent non-coplanar faces that will be rebuilt
    # against the moved loop.  Coplanar neighbours remain in place.
    to_remove = [face] + [info[0] for info in linked_infos]
    seen = set()
    for f in to_remove:
        if not f or not f.is_valid or f in seen:
            continue
        seen.add(f)
        try:
            bm.faces.remove(f)
        except Exception:
            pass

    # Rebuild stretched adjacent faces by replacing vertices that belonged to
    # the selected face with their moved copies.
    rebuilt = 0
    for _old_face, verts, target_normal in linked_infos:
        verts2 = [vmap.get(v, v) for v in verts]
        f = _create_oriented_face(bm, verts2, target_normal)
        if f:
            rebuilt += 1
        else:
            rebuilt += _new_face_tri_fallback(bm, verts2)

    # New pushed/pulled face. Use the captured normal because the original
    # BMesh face has already been removed above.
    _create_oriented_face(bm, new, source_face_normal)

    # Connector walls only where SU should keep a step: free/coplanar edges.
    made_walls = 0
    for o0, o1, n1, n0 in wall_edges:
        made_walls += _new_face_tri_fallback(bm, [o0, o1, n1, n0])

    # SU default non-Ctrl push/pull should not keep the local side seam that
    # represents Ctrl/copy push-pull.  Clean only side-plane seams around this
    # operation, never cap/ring/cylinder structure.
    _dissolve_su_default_side_seams(obj, bm, old + new, push_normal_world=normal_world)

    return True



def _is_mesh_planar_sheet(obj, bm, normal_world, *, tol=0.002):
    """True when the whole current mesh is still a flat sheet in this plane."""
    try:
        bm.verts.ensure_lookup_table()
    except Exception:
        pass
    verts = [v for v in bm.verts if v.is_valid]
    if not verts:
        return False
    n = _safe_normal(normal_world)
    mw = obj.matrix_world
    vals = [(mw @ v.co).dot(n) for v in verts]
    return (max(vals) - min(vals)) <= tol


def _edge_has_external_boundary_for_face(obj, face, edge):
    """Boundary/non-coplanar edges mark faces that belong to an offset ring band."""
    if not edge or not edge.is_valid:
        return False
    linked = [lf for lf in edge.link_faces if lf is not face and lf.is_valid]
    if not linked:
        return True
    for lf in linked:
        if not _is_coplanar_world(obj, face, lf):
            return True
    return False


def _face_has_external_boundary(obj, face):
    if not face or not face.is_valid:
        return False
    return any(_edge_has_external_boundary_for_face(obj, face, e) for e in face.edges)


def _boundary_loops_for_face_group(faces):
    """Return boundary loops for a face group; only count is used by the caller."""
    face_set = set(faces or [])
    if not face_set:
        return []

    boundary_edges = []
    seen_edges = set()
    for f in list(face_set):
        if not f or not f.is_valid:
            continue
        for e in f.edges:
            if e in seen_edges or not e.is_valid:
                continue
            linked_in_group = sum(1 for lf in e.link_faces if lf in face_set and lf.is_valid)
            if linked_in_group == 1:
                boundary_edges.append(e)
                seen_edges.add(e)

    if not boundary_edges:
        return []

    adj = {}
    for e in boundary_edges:
        a, b = e.verts
        adj.setdefault(a, []).append((b, e))
        adj.setdefault(b, []).append((a, e))

    # SketchUp offset bands are simple cycles.  If Blender generated a branched
    # boundary, decline the group path and let the single-face path handle it.
    if any(len(items) != 2 for items in adj.values()):
        return []

    unused = set(boundary_edges)
    loops = []
    while unused:
        start_edge = next(iter(unused))
        start_v = start_edge.verts[0]
        cur = start_v
        prev_edge = None
        loop = [cur]
        guard = 0
        while guard < len(boundary_edges) + 4:
            guard += 1
            candidates = [(v, e) for v, e in adj.get(cur, []) if e is not prev_edge]
            if not candidates:
                break
            # Prefer an unused edge while walking the current loop.
            nxt, e = None, None
            for v2, e2 in candidates:
                if e2 in unused:
                    nxt, e = v2, e2
                    break
            if e is None:
                nxt, e = candidates[0]
            if e in unused:
                unused.remove(e)
            if nxt is start_v:
                loops.append(loop)
                break
            if nxt in loop:
                break
            loop.append(nxt)
            prev_edge = e
            cur = nxt

        # Avoid infinite loops on malformed boundaries.
        if guard >= len(boundary_edges) + 4:
            break

    return loops


def _collect_planar_annular_band_faces(obj, bm, start_face, normal_world):
    """Collect an offset ring/annulus face region on a flat sheet.

    Blender cannot store a single face with an inner loop the way SketchUp does,
    so our Offset tool represents the annulus as many coplanar faces.  Clicking
    any one band segment should push/pull the whole annular face.  We collect
    only coplanar faces that touch an external boundary, which excludes the
    inner cap face, then require the group to have at least two boundary loops.
    """
    if not start_face or not start_face.is_valid:
        return []
    if not _is_mesh_planar_sheet(obj, bm, normal_world):
        return []
    if not _face_has_external_boundary(obj, start_face):
        return []

    group = set()
    stack = [start_face]
    while stack:
        f = stack.pop()
        if not f or not f.is_valid or f in group:
            continue
        if not _is_coplanar_world(obj, start_face, f):
            continue
        if not _face_has_external_boundary(obj, f):
            continue
        group.add(f)
        for e in f.edges:
            for lf in e.link_faces:
                if lf is f or not lf.is_valid or lf in group:
                    continue
                if _is_coplanar_world(obj, f, lf) and _face_has_external_boundary(obj, lf):
                    stack.append(lf)

    if len(group) < 2:
        return []
    loops = _boundary_loops_for_face_group(group)
    if len(loops) < 2:
        return []
    return list(group)


def _extrude_planar_face_group_like_su(obj, bm, faces, distance, normal_world, *, preserve_start_faces=True):
    """Push/Pull a SketchUp-style annular face made of several Blender faces."""
    faces = [f for f in (faces or []) if f and f.is_valid]
    if not faces or abs(distance) < MIN_DISTANCE:
        return False

    try:
        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        bm.faces.ensure_lookup_table()
    except Exception:
        pass

    geom = []
    seen = set()
    for f in faces:
        for g in [f] + list(f.edges) + list(f.verts):
            if g not in seen:
                geom.append(g)
                seen.add(g)

    offset_local = obj.matrix_world.inverted().to_3x3() @ (_safe_normal(normal_world) * distance)
    try:
        res = bmesh.ops.extrude_face_region(bm, geom=geom)
    except Exception as exc:
        print(f"[SU PushPull] annular region extrude failed: {exc}")
        return False

    new_verts = [g for g in res.get('geom', []) if isinstance(g, bmesh.types.BMVert)]
    if not new_verts:
        return False
    bmesh.ops.translate(bm, vec=offset_local, verts=new_verts)

    if not preserve_start_faces:
        for f in faces:
            if f.is_valid:
                try:
                    bm.faces.remove(f)
                except Exception:
                    pass

    try:
        bm.normal_update()
    except Exception:
        pass
    return True


def _extrude_region_like_su(obj, bm, face, distance, normal_world, *, preserve_start_face=False, cleanup_side_seams=True):
    """Default SketchUp-style Push/Pull using native BMesh region extrusion.

    v1.2.14 replaces the fragile hand-built side-wall path with
    ``bmesh.ops.extrude_face_region``.  The manual path made the split-cube
    case look like Ctrl/copy push-pull: it preserved start seams and then tried
    to hide/dissolve them afterwards.  Native region extrusion lets BMesh build
    a manifold region first; we then do only a tiny local n-gon merge on
    coplanar side faces to get SU's default "stretch adjacent face" look.

    Rules:
    - free single faces keep the original face as the base cap;
    - faces on an existing solid remove the original cap after extrusion, so
      default push-pull does not leave the Ctrl-style start face;
    - only side-plane seams near this operation may be merged, never caps,
      offset rings, cylinder segment edges or through-hole rings.
    """
    if abs(distance) < MIN_DISTANCE:
        return True

    try:
        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        bm.faces.ensure_lookup_table()
    except Exception:
        pass

    if not face or not face.is_valid or len(face.verts) < 3:
        return False

    offset_local = obj.matrix_world.inverted().to_3x3() @ (_safe_normal(normal_world) * distance)
    keep_original_face = bool(preserve_start_face) or _is_free_single_face(face)

    orig_verts = list(face.verts)
    orig_edges = list(face.edges)
    orig_normal = face.normal.copy()

    # Candidate start seams from the original selected boundary.  These are the
    # left/right edges in the split-cube lower-face case.  After extrusion they
    # can become coplanar side seams and are safe to dissolve surgically.
    original_side_edges = []
    for e in orig_edges:
        try:
            linked = [lf for lf in e.link_faces if lf is not face and lf.is_valid]
            if any((not _is_coplanar_world(obj, face, lf)) for lf in linked):
                original_side_edges.append(e)
        except Exception:
            pass

    # Build a real manifold extrusion first.  Passing the face, its boundary
    # edges and vertices makes Blender create the side region consistently for
    # both independent SU faces and subfaces already embedded in a solid.
    geom_to_extrude = [face] + orig_edges + orig_verts
    try:
        res = bmesh.ops.extrude_face_region(bm, geom=geom_to_extrude)
    except Exception as exc:
        print(f"[SU PushPull] native region extrude failed, fallback to manual stretch: {exc}")
        if keep_original_face:
            new = [bm.verts.new(v.co + offset_local) for v in orig_verts]
            _create_oriented_face(bm, new, orig_normal)
            for i in range(len(orig_verts)):
                o0 = orig_verts[i]
                o1 = orig_verts[(i + 1) % len(orig_verts)]
                n1 = new[(i + 1) % len(new)]
                n0 = new[i]
                _new_face_tri_fallback(bm, [o0, o1, n1, n0])
            return True
        return _stretch_face_like_su(obj, bm, face, distance, normal_world)

    new_verts = [g for g in res.get('geom', []) if isinstance(g, bmesh.types.BMVert)]
    if not new_verts:
        return False

    bmesh.ops.translate(bm, vec=offset_local, verts=new_verts)

    # On solids, remove the start cap.  Keeping it is the SU Ctrl/copy behavior
    # and is the root of the visible seam/tunnel artifacts in the split-side
    # regression.  Free faces keep it as the bottom cap of the new prism.
    if not keep_original_face and face.is_valid:
        try:
            bm.faces.remove(face)
        except Exception:
            pass

    # Recalculate normals before coplanar tests; BMesh can leave freshly
    # extruded side normals stale until normal_update.
    try:
        bm.normal_update()
    except Exception:
        pass

    touched_verts = list(set(orig_verts + new_verts))
    # First remove only original-boundary seams that became coplanar side seams.
    # This directly addresses the lower-half split-cube push where SU should not
    # show the vertical Ctrl-style start line.
    if cleanup_side_seams and not preserve_start_face:
        _dissolve_original_boundary_side_seams(
            obj, bm, original_side_edges, push_normal_world=normal_world
        )
        _dissolve_su_default_side_seams(obj, bm, touched_verts, push_normal_world=normal_world)

    return True


# ---------------------------------------------------------------------------
# 主入口
# ---------------------------------------------------------------------------

def push_pull_face(context, obj, face_index, distance, face_normal_world=None, *, ctrl_copy=False):
    if not obj or obj.type != 'MESH':
        return False

    if abs(distance) < MIN_DISTANCE:
        return True

    try:
        if context.active_object and context.active_object.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')

        bpy.ops.object.select_all(action='DESELECT')
        obj.select_set(True)
        context.view_layer.objects.active = obj

        me = obj.data
        bm = bmesh.new()
        bm.from_mesh(me)
        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        bm.faces.ensure_lookup_table()

        try:
            if face_index < 0 or face_index >= len(bm.faces):
                return False

            face = bm.faces[face_index]
            normal_world = _safe_normal(face_normal_world) if face_normal_world else _face_normal_world(obj, face)

            # SketchUp stores an offset ring as one face with an inner loop.
            # Blender stores it as several coplanar faces.  On a flat sheet,
            # pushing any segment of that band should push the whole annular
            # region, matching the user's rectangle/circle outer-face cases.
            annular_faces = _collect_planar_annular_band_faces(obj, bm, face, normal_world)
            if annular_faces:
                ok = _extrude_planar_face_group_like_su(
                    obj, bm, annular_faces, distance, normal_world, preserve_start_faces=True
                )
                if ok:
                    bm.normal_update()
                    try:
                        bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
                    except Exception:
                        pass
                    bm.to_mesh(me)
                    me.update()
                    _safe_undo_push("SU PushPull Annular Face")
                    print(f"[SU PushPull] V12.32 extruded annular planar region faces={len(annular_faces)} distance={distance:.6f}")
                    return True

            # v1.5.22: mirrored split-side outward pull.  The router has
            # normalized the operation to (+distance, visual-outward normal),
            # but the BMesh face normal still points inward.  Do not translate
            # shared vertices and do not use CSG; both have already produced
            # large diagonal artifacts in model 2.  Use the previous release's
            # region extrusion semantics with the start cap removed.
            if (
                not ctrl_copy
                and _is_mirrored_split_shell_outward(face, obj, normal_world, distance)
            ):
                # v1.5.23: do not extrude the repaired BMesh footprint.  Use
                # the clean rectangular envelope of the clicked split-side
                # region, matching the already-correct model 1 semantics.
                ok = _rectangular_region_pushpull_like_su(
                    obj,
                    bm,
                    face,
                    distance,
                    normal_world,
                    reason="mirrored split shell outward",
                )
                if ok:
                    bm.normal_update()
                    try:
                        bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
                    except Exception:
                        pass
                    bm.to_mesh(me)
                    me.update()
                    _safe_undo_push("SU PushPull Mirrored Split Rect")
                    print(f"[SU PushPull] V12.38 mirrored split-shell rectangular push | distance={distance:.6f}")
                    return True

            # Whole exposed shell faces should behave like SketchUp face
            # translation in both directions unless Ctrl copy mode is active.
            # Ctrl copy deliberately preserves the start face and creates a
            # visible segment line, so it must bypass shell translation.
            # v1.5.15: do not translate an outward shell face when its
            # neighbours are already complex from a previous local Push/Pull.
            # The inward-first split-cube case looks like a shell face after the
            # first recess, but moving its vertices stretches L-shaped /
            # triangulated neighbours into the slanted ghost panels reported in
            # model 2. In that outward + complex case we intentionally fall
            # through to native face-region extrusion, which preserves the
            # surrounding recess and builds only the new protrusion side walls.
            shell_can_translate = (
                not ctrl_copy
                and _can_translate_shell_face_along_normal(face, obj, normal_world, distance)
            )
            if shell_can_translate and distance > 0.0 and _has_complex_adjacent_topology(face, obj):
                shell_can_translate = False

            if shell_can_translate:
                _move_whole_shell_face(obj, bm, face, distance, normal_world)
                bm.normal_update()
                try:
                    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
                except Exception:
                    pass
                bm.to_mesh(me)
                me.update()
                _safe_undo_push("SU PushPull Move Shell Face")
                print(f"[SU PushPull] V12.32 moved shell face | distance={distance:.6f}")
                return True

            # v1.5.18: inward-first split-cube model 2 still exposed a thin
            # repair/start panel when the second outward push fell through to
            # native face-region extrusion.  For an outward shell face with
            # complex neighbours, use the older SU stretch builder instead:
            # move only the selected face loop, rebuild adjacent non-coplanar
            # panels against the moved loop, and create connector walls only
            # where a coplanar split neighbour requires a real step.  This is
            # the same semantic family as the previous release route, but avoids
            # Boolean/native-extrude cap ghosts in the inward-first sequence.
            if (
                not ctrl_copy
                and distance > 0.0
                and _has_complex_adjacent_topology(face, obj)
            ):
                # v1.5.25: model 2's second outward push can still have a
                # coplanar split/recess neighbour after the first inward push.
                # v1.5.24 skipped the rectangular route when coplanar neighbours
                # existed, so it fell through to the dirty native/stretch path
                # and produced the large diagonal panel shown in the screenshot.
                # Treat every positive complex shell split face as a clean
                # user-picked rectangular region first; only if normalization
                # fails do we fall back to the generic stretch builder.
                #
                # v1.5.24: model 2 is the same split-side semantic problem as
                # model 1, but reached in the opposite order.  The prior
                # complex-shell stretch path still consumed repaired neighbour
                # topology from the first inward recess and rebuilt it as large
                # diagonal panels.  For a positive outward pull on an exposed
                # complex shell face, first rebuild the clicked region as a
                # clean rectangular SU face, exactly as the mirrored branch does.
                # This keeps the previous upper recess intact and only creates
                # the lower protrusion.  Fall back to stretch only if the panel
                # cannot be normalized to a rectangle.
                ok = _rectangular_region_pushpull_like_su(
                    obj,
                    bm,
                    face,
                    distance,
                    normal_world,
                    reason="complex shell outward split panel",
                )
                if ok:
                    bm.normal_update()
                    try:
                        bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
                    except Exception:
                        pass
                    bm.to_mesh(me)
                    me.update()
                    _safe_undo_push("SU PushPull Complex Shell Rect")
                    print(f"[SU PushPull] V12.39 complex shell rectangular split push | distance={distance:.6f}")
                    return True

                ok = _stretch_face_like_su(obj, bm, face, distance, normal_world)
                if ok:
                    bm.normal_update()
                    try:
                        bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
                    except Exception:
                        pass
                    bm.to_mesh(me)
                    me.update()
                    _safe_undo_push("SU PushPull Complex Shell Stretch")
                    print(f"[SU PushPull] V12.36 stretched complex shell face | distance={distance:.6f}")
                    return True

            # 子面反向贯穿。Ctrl copy mode should not punch through; it creates
            # a copied extrusion segment instead.
            if (not ctrl_copy) and distance < 0.0 and len(face.verts) >= 3 and _has_coplanar_neighbors(face, obj):
                back_face, back_dist = _find_back_face_for_through(
                    obj,
                    bm,
                    face,
                    normal_world,
                    abs(distance)
                )

                if back_face is not None and back_dist is not None and len(back_face.verts) >= 3:
                    ok = _through_push_to_back(obj, bm, face, back_face, back_dist, normal_world)
                    if ok:
                        bm.normal_update()
                        try:
                            bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
                        except Exception:
                            pass
                        bm.to_mesh(me)
                        me.update()
                        _safe_undo_push("SU PushPull Through Hole")
                        print("[SU PushPull] V12 sub-face push-through clean hole")
                        return True

            # v1.5.18: a solid face that is still coplanar-split and pushed
            # inward is the first half of the user's model-2 sequence.  Native
            # region extrusion leaves a small start/repair panel that survives
            # the following lower-face outward push.  The SU stretch builder is
            # the right local semantics here: non-coplanar shell faces are
            # rebuilt to the moved loop, while the shared coplanar split edge
            # keeps one true connector wall.  Through-hole handling has already
            # had a chance above, so this covers only shallow recesses.
            if (
                not ctrl_copy
                and distance < 0.0
                and _has_coplanar_neighbors(face, obj)
                and not _is_mesh_planar_sheet(obj, bm, normal_world)
            ):
                # v1.5.23: the first step of model 2 is a clean split-side
                # inward recess.  Build it from the clicked rectangle instead
                # of stretching any repaired BMesh footprint; this leaves a
                # clean rectangular lower panel for the following outward pull.
                ok = _rectangular_region_pushpull_like_su(
                    obj,
                    bm,
                    face,
                    distance,
                    normal_world,
                    reason="split coplanar inward recess",
                )
                if not ok:
                    ok = _stretch_face_like_su(obj, bm, face, distance, normal_world)
                if ok:
                    bm.normal_update()
                    try:
                        bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
                    except Exception:
                        pass
                    bm.to_mesh(me)
                    me.update()
                    _safe_undo_push("SU PushPull Split Inward Rect")
                    print(f"[SU PushPull] V12.38 rectangular split inward face | distance={distance:.6f}")
                    return True

            # v1.5.13: borrow the previous release backend for split faces.
            # The hand-written local-stretch path in V12.33 could rebuild
            # neighbouring panels as translucent/twisted surfaces in Blender
            # perspective view after an outward-then-inward split-cube sequence.
            # The release path, based on native BMesh face-region extrusion with
            # the original cap removed and local seam cleanup, is more stable
            # for the user's 1/2 split side models.  Ctrl copy still preserves
            # the start face by passing preserve_start_face=True below.

            # v1.2.5 safety rollback:
            # Do not translate shell-face vertices in this phase.  The move path
            # looks attractive for a simple cube side, but after a face has been
            # split or locally pushed it is very easy to misclassify a remaining
            # subface as a whole shell face.  Moving shared vertices then tears
            # adjacent geometry and creates the triangular side artifacts reported
            # in bug8.  A topology extrusion with the original face removed is
            # more conservative and keeps the mesh closed for both whole shell
            # faces and split subfaces.

            # 子面/单面/实体外表面普通推拉
            _extrude_region_like_su(
                obj,
                bm,
                face,
                distance,
                normal_world,
                preserve_start_face=bool(ctrl_copy),
                cleanup_side_seams=not bool(ctrl_copy),
            )
            bm.normal_update()
            try:
                bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
            except Exception:
                pass
            bm.to_mesh(me)
            me.update()
            _safe_undo_push("SU PushPull Extrude")
            print(f"[SU PushPull] V12.32 extruded region | distance={distance:.6f} ctrl_copy={bool(ctrl_copy)}")
            return True

        finally:
            bm.free()

    except Exception as e:
        print(f"[SU PushPull] V12 failed: {e}")
        try:
            if context.active_object and context.active_object.mode != 'OBJECT':
                bpy.ops.object.mode_set(mode='OBJECT')
        except Exception:
            pass
        return False
