
# su_modeling_mode/core/topology_split.py
# -*- coding: utf-8 -*-
"""
SU Modeling Mode - Topology Split V9.2 SAFE

目标：
1. 修复“矩形工具在已有面上画矩形导致破面/乱布线”；
2. 保留：
   - 大面上一条线分面；
   - 四边形闭合轮廓切入；
   - 三角形闭合轮廓切入；
3. 矩形切入强制使用确定性四环面重建，不再使用放射状布线；
4. 不自动清理共面边。
"""

import math
import bpy
import bmesh
from mathutils import Vector
from mathutils.geometry import tessellate_polygon

EPS = 1e-9
PLANE_EPS = 0.006
INSIDE_EPS = 0.006
MIN_AREA = 1e-8


class CommitResult:
    def __init__(self, ok=False, label=""):
        self.ok = bool(ok)
        self.label = label or ""

    def __bool__(self):
        return self.ok

    def __iter__(self):
        yield self.ok
        yield self.label

    def __repr__(self):
        return f"CommitResult(ok={self.ok!r}, label={self.label!r})"


def _commit_result(ok, label=""):
    return CommitResult(ok, label)


# ---------------------------------------------------------------------------
# 基础数学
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
    d = Vector(p) - origin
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


def _point_in_poly(p, poly, eps=1e-7):
    inside = False
    n = len(poly)
    for i in range(n):
        a = poly[i]
        b = poly[(i + 1) % n]
        ab = b - a

        if ab.length > EPS:
            t = max(0.0, min(1.0, (p - a).dot(ab) / ab.dot(ab)))
            c = a + ab * t
            if (p - c).length <= eps:
                return True

        if ((a.y > p.y) != (b.y > p.y)):
            x = (b.x - a.x) * (p.y - a.y) / ((b.y - a.y) if abs(b.y - a.y) > EPS else EPS) + a.x
            if p.x < x:
                inside = not inside

    return inside


def _line_intersection_2d(p, r, q, s):
    den = r.x * s.y - r.y * s.x
    if abs(den) < EPS:
        return None
    qp = q - p
    t = (qp.x * s.y - qp.y * s.x) / den
    u = (qp.x * r.y - qp.y * r.x) / den
    return t, u, p + r * t


def _segment_line_boundary_intersections(poly2, a2, b2):
    d = b2 - a2
    if d.length < EPS:
        return []

    hits = []
    for i in range(len(poly2)):
        p = poly2[i]
        q = poly2[(i + 1) % len(poly2)]
        e = q - p
        res = _line_intersection_2d(a2, d, p, e)
        if not res:
            continue
        t, u, x = res
        if -1e-6 <= u <= 1.0 + 1e-6:
            duplicate = False
            for h in hits:
                if (h["co"] - x).length < 1e-6:
                    duplicate = True
                    break
            if not duplicate:
                hits.append({
                    "t": t,
                    "edge": i,
                    "edge_t": max(0.0, min(1.0, u)),
                    "co": x
                })
    hits.sort(key=lambda h: h["t"])
    return hits


def _dedupe_loop(points, eps=0.001):
    out = []
    for p in points:
        p = Vector(p)
        if not out or (p - out[-1]).length > eps:
            out.append(p)
    if len(out) > 1 and (out[0] - out[-1]).length < eps:
        out.pop()
    return out


def _nearest_existing_vert(bm, co_local, eps=0.0005):
    best = None
    best_d = eps
    for v in bm.verts:
        d = (v.co - co_local).length
        if d < best_d:
            best = v
            best_d = d
    return best


def _get_or_create_vert(bm, co_local, eps=0.0005):
    v = _nearest_existing_vert(bm, co_local, eps)
    if v:
        return v
    return bm.verts.new(co_local)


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


def _order_ccw(items, coords2):
    c = sum(coords2, Vector((0, 0))) / len(coords2)
    order = sorted(
        range(len(coords2)),
        key=lambda i: math.atan2((coords2[i] - c).y, (coords2[i] - c).x)
    )
    items = [items[i] for i in order]
    coords2 = [coords2[i] for i in order]

    if _signed_area(coords2) < 0:
        items.reverse()
        coords2.reverse()

    return items, coords2


def _ensure_object_mode(context):
    if context.active_object and context.active_object.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")


def _undo_push(message):
    try:
        bpy.ops.ed.undo_push(message=message)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# 查找目标面
# ---------------------------------------------------------------------------

def _face_world_data(obj, face):
    mw = obj.matrix_world
    verts_w = [mw @ v.co for v in face.verts]
    center = sum(verts_w, Vector((0, 0, 0))) / len(verts_w)
    normal = _safe_normal(mw.to_3x3() @ face.normal)
    return verts_w, center, normal


def _find_face_for_points(context, points_world, target_obj=None, target_face_index=None):
    objs = []
    if target_obj and getattr(target_obj, "type", None) == "MESH":
        objs = [target_obj]
    else:
        objs = [o for o in context.scene.objects if o.type == "MESH" and o.visible_get()]

    for obj in objs:
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        bm.faces.ensure_lookup_table()

        try:
            indices = range(len(bm.faces))
            if target_face_index is not None:
                try:
                    ti = int(target_face_index)
                    if 0 <= ti < len(bm.faces):
                        indices = [ti]
                except Exception:
                    pass

            for idx in indices:
                f = bm.faces[idx]
                if len(f.verts) < 3:
                    continue

                verts_w, origin, normal = _face_world_data(obj, f)
                u, v, n = _make_basis(normal)
                outer2 = [_to_2d(p, origin, u, v) for p in verts_w]

                if abs(_signed_area(outer2)) < MIN_AREA:
                    continue

                ok = True
                for pw in points_world:
                    pw = Vector(pw)
                    plane_dist = abs((pw - origin).dot(n))
                    pp = pw - n * (pw - origin).dot(n)
                    p2 = _to_2d(pp, origin, u, v)
                    if plane_dist > PLANE_EPS or not _point_in_poly(p2, outer2, eps=INSIDE_EPS):
                        ok = False
                        break

                if ok:
                    return obj, idx

        finally:
            bm.free()

    return None, None


# ---------------------------------------------------------------------------
# 一条线分割已有面
# ---------------------------------------------------------------------------

def try_split_face_by_segment(context, start_world, end_world, target_obj=None, target_face_index=None):
    a = Vector(start_world)
    b = Vector(end_world)
    if (b - a).length < 0.001:
        return False

    obj, face_index = _find_face_for_points(context, [a, b], target_obj, target_face_index)
    if not obj:
        return False

    _ensure_object_mode(context)

    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()
    bm.faces.ensure_lookup_table()

    try:
        if face_index >= len(bm.faces):
            return False
        face = bm.faces[face_index]
        if len(face.verts) < 4:
            return False

        mw = obj.matrix_world
        inv = mw.inverted()
        verts_w, origin, normal = _face_world_data(obj, face)
        u, v, n = _make_basis(normal)
        outer2 = [_to_2d(p, origin, u, v) for p in verts_w]
        a2 = _to_2d(a, origin, u, v)
        b2 = _to_2d(b, origin, u, v)

        hits = _segment_line_boundary_intersections(outer2, a2, b2)
        if len(hits) < 2:
            return False

        h1, h2 = hits[0], hits[-1]
        if (h1["co"] - h2["co"]).length < 0.001:
            return False

        p1w = _from_2d(h1["co"], origin, u, v)
        p2w = _from_2d(h2["co"], origin, u, v)
        p1 = _get_or_create_vert(bm, inv @ p1w)
        p2 = _get_or_create_vert(bm, inv @ p2w)

        loop = list(face.verts)
        insertions = sorted(
            [(h1["edge"], h1["edge_t"], p1), (h2["edge"], h2["edge_t"], p2)],
            key=lambda x: (x[0], x[1]),
            reverse=True
        )

        for edge_idx, edge_t, nv in insertions:
            av = loop[edge_idx]
            bv = loop[(edge_idx + 1) % len(loop)]
            if (nv.co - av.co).length < 0.0005:
                nv = av
            elif (nv.co - bv.co).length < 0.0005:
                nv = bv
            else:
                loop.insert(edge_idx + 1, nv)

        i1 = min(range(len(loop)), key=lambda i: (loop[i].co - p1.co).length)
        i2 = min(range(len(loop)), key=lambda i: (loop[i].co - p2.co).length)
        if i1 == i2:
            return False

        def path_between(i, j):
            out = []
            k = i
            while True:
                out.append(loop[k])
                if k == j:
                    break
                k = (k + 1) % len(loop)
            return out

        poly_a = path_between(i1, i2)
        poly_b = path_between(i2, i1)

        if len(poly_a) < 3 or len(poly_b) < 3:
            return False

        bm.faces.remove(face)
        _new_face_safe(bm, poly_a)
        _new_face_safe(bm, poly_b)

        bm.normal_update()
        try:
            bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
        except Exception:
            pass

        bm.to_mesh(obj.data)
        obj.data.update()
        _undo_push("SU Face Split")

        print(f"[SU TopologySplit] face split on {obj.name}")
        return True

    except Exception as e:
        print(f"[SU TopologySplit] face split failed: {e}")
        return False

    finally:
        bm.free()


def _guess_target_from_snap(snap_a=None, snap_b=None, target_obj=None, target_face_index=None):
    if target_obj is not None:
        return target_obj, target_face_index

    for s in (snap_a, snap_b):
        if s is None:
            continue

        if isinstance(s, dict):
            obj = s.get("obj") or s.get("object") or s.get("hit_obj") or s.get("target_obj")
            idx = s.get("face_index", s.get("poly_index", s.get("index", s.get("target_face_index", None))))
            if obj is not None:
                return obj, idx

        obj = (
            getattr(s, "obj", None)
            or getattr(s, "object", None)
            or getattr(s, "hit_obj", None)
            or getattr(s, "target_obj", None)
        )
        idx = None
        for k in ("face_index", "poly_index", "index", "target_face_index"):
            if hasattr(s, k):
                idx = getattr(s, k)
                break

        if obj is not None:
            return obj, idx

    return None, None


def try_commit_line_to_existing_mesh(context, start_world, end_world, start_snap=None, end_snap=None,
                                     snap_start=None, snap_end=None,
                                     target_obj=None, target_face_index=None):
    s_snap = start_snap if start_snap is not None else snap_start
    e_snap = end_snap if end_snap is not None else snap_end
    g_obj, g_face = _guess_target_from_snap(s_snap, e_snap, target_obj, target_face_index)

    ok = try_split_face_by_segment(
        context,
        start_world,
        end_world,
        target_obj=g_obj,
        target_face_index=g_face
    )
    return _commit_result(ok, "已分割面" if ok else "")


# ---------------------------------------------------------------------------
# 闭合轮廓切入已有面
# ---------------------------------------------------------------------------

def _quad_loop_rebuild(bm, obj, face, loop_world):
    """
    只处理最常见、最安全的情况：
    四边形已有面 + 四边形内部轮廓。

    结果：
    - 1 个内部子面；
    - 4 个周围四边环面；
    不生成斜向放射线。
    """
    loop = _dedupe_loop(loop_world)
    if len(face.verts) != 4 or len(loop) != 4:
        return False

    mw = obj.matrix_world
    inv = mw.inverted()

    outer = list(face.verts)
    outer_w, origin, normal = _face_world_data(obj, face)
    u, v, n = _make_basis(normal)

    outer2 = [_to_2d(p, origin, u, v) for p in outer_w]

    # 投影内部点到目标平面
    inner_w = [Vector(p) - n * (Vector(p) - origin).dot(n) for p in loop]
    inner2 = [_to_2d(p, origin, u, v) for p in inner_w]

    # 所有内环点必须在外环内
    for p2 in inner2:
        if not _point_in_poly(p2, outer2, eps=INSIDE_EPS):
            return False

    outer, outer2 = _order_ccw(outer, outer2)

    # 内环按角度排序，确保和外环同方向
    inner_pairs = list(zip(inner_w, inner2))
    center = sum(inner2, Vector((0, 0))) / 4.0
    inner_pairs.sort(key=lambda pair: math.atan2((pair[1] - center).y, (pair[1] - center).x))
    inner_w = [p[0] for p in inner_pairs]
    inner2 = [p[1] for p in inner_pairs]

    if _signed_area(inner2) < 0:
        inner_w.reverse()
        inner2.reverse()

    inner_verts = [_get_or_create_vert(bm, inv @ p) for p in inner_w]

    bm.faces.remove(face)

    # 内部子面
    _new_face_safe(bm, inner_verts)

    # 四个周围环形面
    for i in range(4):
        ov0 = outer[i]
        ov1 = outer[(i + 1) % 4]
        iv1 = inner_verts[(i + 1) % 4]
        iv0 = inner_verts[i]
        _new_face_safe(bm, [ov0, ov1, iv1, iv0])

    return True


def _generic_loop_tessellate(bm, obj, face, loop_world):
    """
    三角形 / 非四边闭合轮廓兜底：
    创建内部子面 + 外环三角化。
    """
    loop = _dedupe_loop(loop_world)
    if len(loop) < 3:
        return False

    mw = obj.matrix_world
    inv = mw.inverted()

    outer = list(face.verts)
    outer_w, origin, normal = _face_world_data(obj, face)
    u, v, n = _make_basis(normal)

    outer2 = [_to_2d(p, origin, u, v) for p in outer_w]
    inner_w = [Vector(p) - n * (Vector(p) - origin).dot(n) for p in loop]
    inner2 = [_to_2d(p, origin, u, v) for p in inner_w]

    for p2 in inner2:
        if not _point_in_poly(p2, outer2, eps=INSIDE_EPS):
            return False

    outer, outer2 = _order_ccw(outer, outer2)

    # 内环保留用户顺序作为子面；hole 用反向
    inner_verts = [_get_or_create_vert(bm, inv @ p) for p in inner_w]

    if _signed_area(inner2) > 0:
        inner_hole_verts = list(reversed(inner_verts))
        inner2_hole = list(reversed(inner2))
    else:
        inner_hole_verts = inner_verts[:]
        inner2_hole = inner2[:]

    outer3 = [_from_2d(p, origin, u, v) for p in outer2]
    inner3 = [_from_2d(p, origin, u, v) for p in inner2_hole]

    try:
        tris = tessellate_polygon([outer3, inner3])
    except Exception as e:
        print(f"[SU TopologySplit] tessellate failed: {e}")
        return False

    all_verts = outer + inner_hole_verts
    all_2d = outer2 + inner2_hole

    bm.faces.remove(face)

    inner_face = _new_face_safe(bm, inner_verts)
    if inner_face is None:
        return False

    made = 0
    for tri in tris:
        if len(tri) != 3:
            continue

        tri2 = [all_2d[i] for i in tri]
        cen = sum(tri2, Vector((0, 0))) / 3.0

        if _point_in_poly(cen, inner2, eps=1e-7):
            continue
        if not _point_in_poly(cen, outer2, eps=1e-7):
            continue

        if _new_face_safe(bm, [all_verts[i] for i in tri]):
            made += 1

    return made > 0


def try_split_closed_loop_in_existing_face(context, loop_world, target_obj=None, target_face_index=None):
    loop = _dedupe_loop(loop_world)
    if len(loop) < 3:
        return False

    obj, face_index = _find_face_for_points(context, loop, target_obj, target_face_index)
    if not obj:
        return False

    _ensure_object_mode(context)

    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()
    bm.faces.ensure_lookup_table()

    try:
        if face_index >= len(bm.faces):
            return False

        face = bm.faces[face_index]

        # 四边形切入必须走确定性重建，禁止放射状布线
        if len(loop) == 4 and len(face.verts) == 4:
            ok = _quad_loop_rebuild(bm, obj, face, loop)
        else:
            ok = _generic_loop_tessellate(bm, obj, face, loop)

        if not ok:
            return False

        bm.normal_update()
        try:
            bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
        except Exception:
            pass

        bm.to_mesh(obj.data)
        obj.data.update()
        _undo_push("SU Closed Loop Split")

        print(f"[SU TopologySplit] V9.2 closed loop split on {obj.name}")
        return True

    except Exception as e:
        print(f"[SU TopologySplit] closed loop split failed: {e}")
        return False

    finally:
        bm.free()


def try_split_rectangle_in_existing_face(context, rect_world, target_obj=None, target_face_index=None):
    return try_split_closed_loop_in_existing_face(
        context,
        rect_world,
        target_obj=target_obj,
        target_face_index=target_face_index
    )


def try_commit_loop_to_existing_mesh(context, loop_world, snap_start=None, snap_end=None,
                                     target_obj=None, target_face_index=None, snaps=None):
    ok = try_split_closed_loop_in_existing_face(
        context,
        loop_world,
        target_obj=target_obj,
        target_face_index=target_face_index
    )
    return _commit_result(ok, "闭合轮廓已切入面" if ok else "")


def try_commit_closed_loop_to_existing_mesh(context, loop_world, snap_start=None, snap_end=None,
                                            target_obj=None, target_face_index=None, snaps=None):
    ok = try_split_closed_loop_in_existing_face(
        context,
        loop_world,
        target_obj=target_obj,
        target_face_index=target_face_index
    )
    return _commit_result(ok, "闭合轮廓已切入面" if ok else "")


def try_split_loop_in_existing_face(context, loop_world, target_obj=None, target_face_index=None):
    return try_split_closed_loop_in_existing_face(
        context,
        loop_world,
        target_obj=target_obj,
        target_face_index=target_face_index
    )


def project_points_to_face_plane(context, points_world, target_obj=None, target_face_index=None):
    obj, face_index = _find_face_for_points(context, points_world[:1], target_obj, target_face_index)
    if not obj:
        return points_world

    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.faces.ensure_lookup_table()

    try:
        if face_index >= len(bm.faces):
            return points_world

        face = bm.faces[face_index]
        verts_w, origin, normal = _face_world_data(obj, face)
        n = _safe_normal(normal)

        return [Vector(p) - n * (Vector(p) - origin).dot(n) for p in points_world]

    finally:
        bm.free()
