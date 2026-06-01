# su_modeling_mode/core/mesh_ops_pushpull_safe.py
# -*- coding: utf-8 -*-
"""
CSG / Boolean Push/Pull Mesh Ops (V18 / v1.2.28 axis-snapped prism normals)

修复说明：
1. 修复向内推拉时产生“空心盒子”、“多余内墙”、“双层皮”的 Bug。
2. 弃用极不稳定的 recalc_face_normals，改用基于 dot(normal, sweep_vec) 的向量数学强制重构点序，确保拉伸体（Prism）法线 100% 朝外。
3. 引入智能 Epsilon 偏移：
   - 内推 (DIFFERENCE)：临时体起点微微向外凸出，终点微微向内深切，确保完美切开原始表皮，不留残留面。
   - 外拉 (UNION)：临时体起点微微嵌入原模型，确保无缝融合。
4. 增强最后一步的 BMesh 拓扑清理，自动融合并擦除布尔运算在共面边界上留下的多余分割线。
"""

import bpy
import bmesh
from mathutils import Vector

MIN_DISTANCE = 0.0001


def _safe_normal(v, fallback=Vector((0, 0, 1))):
    if v is None or v.length < 1e-9:
        return fallback.copy()
    return v.normalized()


def _snap_pushpull_normal_to_axis(normal_world, tolerance=0.0008):
    """Snap almost-axis-aligned push/pull normals to a clean global axis.

    The split-cube sequence exposes a tiny normal drift after the first CSG
    operation: the upper face reports normals such as (1, 0, -0.0001).  Using
    that microscopic tilt to build the second boolean prism makes the cutter
    slightly wedge-shaped, so Blender's exact boolean leaves extra sliver faces
    and diagonal artifacts.

    SketchUp inference treats this case as a strict axis/face-normal push.  When
    one component overwhelmingly dominates and the other two components are only
    numerical residue, snap the normal to the dominant axis.  Non-axis faces
    keep their original normal.
    """
    n = _safe_normal(normal_world)
    comps = [abs(n.x), abs(n.y), abs(n.z)]
    axis = max(range(3), key=lambda i: comps[i])
    if comps[axis] < 1.0 - tolerance:
        return n
    other = [i for i in range(3) if i != axis]
    if any(comps[i] > tolerance for i in other):
        return n
    sign = 1.0 if (n.x, n.y, n.z)[axis] >= 0 else -1.0
    if axis == 0:
        snapped = Vector((sign, 0, 0))
    elif axis == 1:
        snapped = Vector((0, sign, 0))
    else:
        snapped = Vector((0, 0, sign))
    if (snapped - n).length > 1e-8:
        print(f"[SU PushPull CSG] snapped prism normal {tuple(round(c, 7) for c in n)} -> {tuple(snapped)}")
    return snapped


# ---------------------------------------------------------------------------
# Prism base cleanup helpers
# ---------------------------------------------------------------------------

def _make_basis_from_normal(normal_world):
    n = _safe_normal(normal_world)
    ref = Vector((0, 0, 1))
    if abs(n.dot(ref)) > 0.95:
        ref = Vector((1, 0, 0))
    u = ref.cross(n).normalized()
    v = n.cross(u).normalized()
    return u, v, n


def _signed_area_2d(points):
    if len(points) < 3:
        return 0.0
    area = 0.0
    for i, p in enumerate(points):
        q = points[(i + 1) % len(points)]
        area += p.x * q.y - q.x * p.y
    return area * 0.5


def _remove_duplicate_world_points(points, tol=1e-6):
    clean = []
    for p in points:
        p = Vector(p)
        if not clean or (p - clean[-1]).length > tol:
            clean.append(p)
    if len(clean) > 1 and (clean[0] - clean[-1]).length <= tol:
        clean.pop()
    return clean


def _remove_collinear_world_points(points, normal_world, tol=1e-6):
    pts = _remove_duplicate_world_points(points, tol=tol)
    if len(pts) <= 3:
        return pts
    n = _safe_normal(normal_world)
    changed = True
    guard = 0
    while changed and len(pts) > 3 and guard < 32:
        changed = False
        guard += 1
        out = []
        count = len(pts)
        for i, p in enumerate(pts):
            a = pts[(i - 1) % count]
            b = pts[(i + 1) % count]
            ab = b - a
            ap = p - a
            if ab.length < tol or ap.length < tol:
                changed = True
                continue
            # Distance from p to segment a-b.
            t = max(0.0, min(1.0, ap.dot(ab) / ab.dot(ab)))
            closest = a + ab * t
            linear_dist = (p - closest).length
            # Also require same direction in the face plane so corners are not removed.
            turn = (p - a).cross(b - p).dot(n)
            if linear_dist <= tol * 10.0 and abs(turn) <= tol * 10.0:
                changed = True
                continue
            out.append(p)
        if len(out) >= 3:
            pts = out
    return pts


def _convex_hull_2d(points):
    # Monotonic chain. Returns indices into original points.
    if len(points) <= 3:
        return list(range(len(points)))
    items = sorted([(p.x, p.y, i) for i, p in enumerate(points)])

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower = []
    for item in items:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], item) <= 1e-9:
            lower.pop()
        lower.append(item)
    upper = []
    for item in reversed(items):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], item) <= 1e-9:
            upper.pop()
        upper.append(item)
    hull = lower[:-1] + upper[:-1]
    return [item[2] for item in hull]


def _project_world_points_to_plane(points, normal_world):
    """Project a face footprint onto its best push/pull plane.

    Boolean artifacts after a previous CSG union often leave selected faces with
    tiny epsilon skew, for example x=1.0 at the top vertices and x=0.9999 at
    the lower vertices.  That skew is visually invisible but it makes the next
    boolean prism slightly twisted, which can leave diagonal dark triangles.
    For prism construction we want a clean planar footprint.
    """
    pts = [Vector(p) for p in points]
    if len(pts) < 3:
        return pts
    n = _safe_normal(normal_world)
    origin = sum(pts, Vector((0, 0, 0))) / len(pts)
    projected = []
    max_delta = 0.0
    for p in pts:
        d = (p - origin).dot(n)
        max_delta = max(max_delta, abs(d))
        projected.append(p - n * d)
    if max_delta > 1e-7:
        print(f"[SU PushPull CSG] planarized prism footprint max_delta={max_delta:.8f}")
    return projected


def _normalize_prism_base_points(base_world_pts, normal_world):
    """Return a stable, simple polygon for the temporary boolean prism.

    Boolean artifacts in the split-cube test often come from using a face that
    has accumulated redundant collinear points after the first CSG union.  The
    temporary prism then contains tiny/degenerate side faces, and the second
    inward cut leaves triangular dark artifacts.  This helper keeps the source
    footprint, but removes duplicate/collinear points.  If the remaining loop is
    still an over-detailed convex polygon with the same area as its convex hull,
    the hull is used as a safer prism footprint.
    """
    planar_pts = _project_world_points_to_plane(base_world_pts, normal_world)
    pts = _remove_collinear_world_points(planar_pts, normal_world, tol=1e-6)
    if len(pts) < 3:
        return base_world_pts

    u, v, n = _make_basis_from_normal(normal_world)
    origin = sum(pts, Vector((0, 0, 0))) / len(pts)
    pts2 = [Vector(((p - origin).dot(u), (p - origin).dot(v))) for p in pts]
    area = abs(_signed_area_2d(pts2))

    if len(pts) > 4 and area > 1e-10:
        hull_idx = _convex_hull_2d(pts2)
        if len(hull_idx) >= 3 and len(hull_idx) < len(pts):
            hull2 = [pts2[i] for i in hull_idx]
            hull_area = abs(_signed_area_2d(hull2))
            # Only use the hull when it is effectively the same footprint.  This
            # avoids turning genuinely concave SketchUp faces into filled hulls.
            if hull_area > 1e-10 and abs(hull_area - area) / hull_area < 0.01:
                center2 = sum(hull2, Vector((0, 0))) / len(hull2)
                hull_idx = sorted(hull_idx, key=lambda i: __import__('math').atan2((pts2[i] - center2).y, (pts2[i] - center2).x))
                hull = [pts[i] for i in hull_idx]
                # Preserve original winding relative to input loop.
                hull2_sorted = [pts2[i] for i in hull_idx]
                if _signed_area_2d(hull2_sorted) * _signed_area_2d(pts2) < 0:
                    hull.reverse()
                pts = hull

    if len(pts) != len(base_world_pts):
        print(f"[SU PushPull CSG] normalized prism base: {len(base_world_pts)} -> {len(pts)} verts")
    return pts


def _snap_mesh_vertices_to_axis_planes(obj, normal_world, before_bounds, after_bounds, tol=2.5e-4):
    """Remove tiny CSG epsilon offsets on axis-aligned push/pull planes.

    Boolean overlap intentionally creates coordinates such as x=0.9999 or
    z=1.00005.  They are useful while applying the modifier, but after the
    operation they can make later face picking/reporting slightly skewed.  For
    axis-aligned push/pull only, snap vertices that are within a very small
    tolerance of the pre/post bounding-box planes back onto those planes.
    """
    n = _safe_normal(normal_world)
    axis = None
    if abs(abs(n.x) - 1.0) < 1e-6:
        axis = 0
    elif abs(abs(n.y) - 1.0) < 1e-6:
        axis = 1
    elif abs(abs(n.z) - 1.0) < 1e-6:
        axis = 2
    if axis is None:
        return 0

    targets = set()
    for bounds in (before_bounds, after_bounds):
        if not bounds:
            continue
        targets.add(round(bounds[0][axis], 6))
        targets.add(round(bounds[1][axis], 6))

    if not targets:
        return 0

    inv = obj.matrix_world.inverted()
    mw = obj.matrix_world
    changed = 0
    for v in obj.data.vertices:
        pw = mw @ v.co
        val = (pw.x, pw.y, pw.z)[axis]
        nearest = min(targets, key=lambda t: abs(val - t))
        if abs(val - nearest) <= tol:
            if axis == 0:
                pw.x = nearest
            elif axis == 1:
                pw.y = nearest
            else:
                pw.z = nearest
            v.co = inv @ pw
            changed += 1
    if changed:
        obj.data.update()
        print(f"[SU PushPull CSG] snapped axis-plane vertices: {changed}")
    return changed


def push_pull_face(context, obj, face_index, distance, normal_world):
    if obj is None or obj.type != "MESH":
        return False
    
    if face_index is None or face_index < 0:
        return False
        
    if abs(distance) < MIN_DISTANCE:
        return False

    normal_world_raw = _safe_normal(normal_world)
    normal_world = _snap_pushpull_normal_to_axis(normal_world_raw)
    
    # ==========================================
    # 1. 提取当前面在世界坐标系下的顶点与材质
    # ==========================================
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.faces.ensure_lookup_table()
    
    if face_index >= len(bm.faces):
        bm.free()
        print(f"[SU PushPull CSG] Invalid face index: {face_index}")
        return False
        
    src_face = bm.faces[face_index]
    if not src_face or not src_face.is_valid or len(src_face.verts) < 3:
        bm.free()
        return False
        
    # 智能环境检测：判断是实心切除(差集)还是面片挤出(并集)
    is_union = True
    if distance < 0:
        center_local = src_face.calc_center_median()
        normal_local = src_face.normal
        # 向面背后发射极短的射线探测是否有体积
        ro = center_local - normal_local * 1e-4
        rd = -normal_local
        hit, _, _, _ = obj.ray_cast(ro, rd)
        if hit:
            is_union = False  # 背后有实体，负距离为切洞 (DIFFERENCE)
        else:
            is_union = True   # 背后是空气，负距离为反向挤出 (UNION)

    world_matrix = obj.matrix_world
    base_world_pts_raw = [world_matrix @ v.co for v in src_face.verts]
    base_world_pts = _normalize_prism_base_points(base_world_pts_raw, normal_world)
    mat_index = src_face.material_index
    bm.free()

    before_bounds = None
    try:
        corners = [world_matrix @ Vector(corner) for corner in obj.bound_box]
        before_bounds = (
            Vector((min(p.x for p in corners), min(p.y for p in corners), min(p.z for p in corners))),
            Vector((max(p.x for p in corners), max(p.y for p in corners), max(p.z for p in corners))),
        )
    except Exception:
        before_bounds = None
    
    # ==========================================
    # 2. 计算智能微重叠 (Epsilon Overlap)
    # 彻底解决绝对共面时 Exact 求解器留下的残面
    # ==========================================
    if is_union:
        # UNION (生成体积)：基底嵌入模型内部 0.1mm，顶部精准到达目标
        start_offset = -normal_world * 1e-4
        end_offset = normal_world * distance
    else:
        # DIFFERENCE (挖去体积)：基底凸出模型 0.1mm 确保切透表皮，顶部深切 0.1mm 确保切透背皮
        start_offset = normal_world * 1e-4
        cut_epsilon = max(1e-4, min(0.002, abs(distance) * 0.001))
        end_offset = normal_world * (distance - cut_epsilon)
        
    sweep_vec = end_offset - start_offset
    
    # ==========================================
    # 3. 构造法线绝对正确的拉伸体 (Bulletproof Prism)
    # ==========================================
    prism_mesh = bpy.data.meshes.new("SU_Prism_Mesh")
    prism_obj = bpy.data.objects.new("SU_Prism", prism_mesh)
    context.collection.objects.link(prism_obj)
    
    bm_prism = bmesh.new()
    b_verts = [bm_prism.verts.new(p + start_offset) for p in base_world_pts]
    
    try:
        base_face = bm_prism.faces.new(b_verts)
        
        # 【核心修复】：基于数学严格约束法线
        # 基底面的法线必须永远与拉伸方向 (sweep_vec) 相反。如果同向，说明点序反了，强制翻转。
        if base_face.normal.dot(sweep_vec) > 0:
            base_face.normal_flip()
            
        ordered_b_verts = list(base_face.verts)
        n_verts = len(ordered_b_verts)
        
        # 顶面：位置顺移，但点序逆序，确保法线朝外
        t_verts = [bm_prism.verts.new(v.co + sweep_vec) for v in ordered_b_verts]
        bm_prism.faces.new(list(reversed(t_verts)))
        
        # 侧边侧墙：按照外部观察的逆时针顺序连线，确保侧边法线全部朝外
        for i in range(n_verts):
            v1 = ordered_b_verts[i]
            v2 = ordered_b_verts[(i + 1) % n_verts]
            t1 = t_verts[i]
            t2 = t_verts[(i + 1) % n_verts]
            bm_prism.faces.new((v1, v2, t2, t1))
            
    except Exception as e:
        print(f"[SU PushPull CSG] Prism topology generation error: {e}")
        bm_prism.free()
        bpy.data.objects.remove(prism_obj, do_unlink=True)
        return False

    # 继承原面的材质，移除重叠点，且绝对不要调用 recalc_face_normals
    for f in bm_prism.faces:
        f.material_index = mat_index
    bmesh.ops.remove_doubles(bm_prism, verts=bm_prism.verts, dist=1e-6)
    
    bm_prism.to_mesh(prism_mesh)
    bm_prism.free()
    
    # ==========================================
    # 4. 注入布尔运算
    # ==========================================
    context.view_layer.objects.active = obj
    obj.select_set(True)
    prism_obj.select_set(False)
    
    prism_obj.hide_viewport = True 
    prism_obj.hide_render = True
    
    mod = obj.modifiers.new(name="SU_PushPull_Bool", type='BOOLEAN')
    mod.operation = 'UNION' if is_union else 'DIFFERENCE'
    mod.object = prism_obj
    mod.solver = 'EXACT'
    
    try:
        bpy.ops.object.modifier_apply(modifier=mod.name)
    except Exception as e:
        print(f"[SU PushPull CSG] Boolean apply failed: {e}")
        bpy.data.objects.remove(prism_obj, do_unlink=True)
        return False
        
    bpy.data.objects.remove(prism_obj, do_unlink=True)

    after_bounds = None
    try:
        corners = [obj.matrix_world @ Vector(corner) for corner in obj.bound_box]
        after_bounds = (
            Vector((min(p.x for p in corners), min(p.y for p in corners), min(p.z for p in corners))),
            Vector((max(p.x for p in corners), max(p.y for p in corners), max(p.z for p in corners))),
        )
    except Exception:
        after_bounds = None

    _snap_mesh_vertices_to_axis_planes(obj, normal_world, before_bounds, after_bounds)
    
    # ==========================================
    # 5. BMesh 拓扑清理 (清理共面产生的多余线条)
    # ==========================================
    bm_clean = bmesh.new()
    bm_clean.from_mesh(obj.data)
    
    # 修复因 epsilon 微重叠产生的阶梯缝隙点，并先清掉退化边/面。
    try:
        bmesh.ops.dissolve_degenerate(bm_clean, edges=list(bm_clean.edges), dist=1e-7)
    except Exception:
        pass
    bmesh.ops.remove_doubles(bm_clean, verts=bm_clean.verts, dist=1.5e-4)
    
    # 查找并溶解共面边（抹去图里出现在顶面和侧面的多余线条）。
    # 注意只处理 manifold 共面边，不碰边界/洞口边。
    edges_to_dissolve = []
    for edge in bm_clean.edges:
        if edge.is_manifold and len(edge.link_faces) == 2:
            angle = edge.calc_face_angle_signed()
            if abs(angle) < 0.01: 
                edges_to_dissolve.append(edge)
                
    dissolved_count = len(edges_to_dissolve)
    if edges_to_dissolve:
        try:
            bmesh.ops.dissolve_edges(bm_clean, edges=edges_to_dissolve, use_verts=True)
        except Exception:
            dissolved_count = 0
            pass
            
    bm_clean.normal_update()
    bm_clean.to_mesh(obj.data)
    bm_clean.free()
    obj.data.update()
    
    print(f"[SU PushPull CSG] Executed successfully. Op: {mod.operation}, Dist: {distance:.6f}, dissolved={dissolved_count}")
    return True