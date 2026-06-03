
# su_modeling_mode/core/snap_engine.py
# -*- coding: utf-8 -*-
"""
SU Snap Engine V2

统一吸附引擎增强版。

V1 已支持：
1. Mesh 顶点；
2. Mesh 边中点；
3. Mesh 面中心；
4. Mesh 对象原点；
5. Mesh 包围盒中心；
6. Curve Bezier 锚点；
7. Curve Bezier 手柄点；
8. Curve 对象原点；
9. Curve 包围盒中心；
10. 根据鼠标屏幕坐标查找最近吸附点。

V2 新增：
1. Mesh 边上最近点吸附 EDGE_POINT；
2. 屏幕空间线段距离判断；
3. 吸附优先级系统；
4. 同等距离下，顶点 / 曲线锚点优先于边点；
5. 返回 candidate.screen_position，便于工具 HUD / overlay 使用；
6. 支持从 WindowManager 读取全局吸附设置；
7. make_default_snap_engine(context) 可使用当前设置。

吸附优先级：
- 曲线锚点 / Mesh 顶点：最高；
- 边中点；
- 边上最近点；
- 面中心；
- 对象原点；
- 包围盒中心；
- 曲线手柄：最低，默认关闭。

说明：
- V2 尽量保持与 V1 API 兼容；
- 旧工具中 SUSnapEngine(pixel_radius=30.0) 的用法仍可继续工作；
- 新增能力默认开启 edge point；
- 如果边点吸附过强，可以通过 use_edge_points=False 关闭。
"""

from dataclasses import dataclass
from mathutils import Vector
from bpy_extras.view3d_utils import location_3d_to_region_2d, region_2d_to_origin_3d, region_2d_to_vector_3d


SNAP_VERTEX = "VERTEX"
SNAP_EDGE_MID = "EDGE_MID"
SNAP_EDGE_POINT = "EDGE_POINT"
SNAP_FACE_CENTER = "FACE_CENTER"
SNAP_OBJECT_ORIGIN = "OBJECT_ORIGIN"
SNAP_BOUNDS_CENTER = "BOUNDS_CENTER"
SNAP_CURVE_POINT = "CURVE_POINT"
SNAP_CURVE_HANDLE = "CURVE_HANDLE"
SNAP_GUIDE_POINT = "GUIDE_POINT"
SNAP_GUIDE_LINE = "GUIDE_LINE"


DEFAULT_PIXEL_RADIUS = 28.0


SNAP_TYPE_COLORS = {
    SNAP_VERTEX: (0.15, 1.0, 0.15, 1.0),
    SNAP_CURVE_POINT: (0.15, 1.0, 0.15, 1.0),
    SNAP_GUIDE_POINT: (0.15, 1.0, 0.15, 1.0),
    SNAP_EDGE_MID: (1.0, 0.1, 0.1, 1.0),
    SNAP_EDGE_POINT: (0.0, 0.8, 1.0, 1.0),
    SNAP_GUIDE_LINE: (0.0, 0.8, 1.0, 1.0),
    SNAP_FACE_CENTER: (1.0, 0.85, 0.1, 1.0),
    SNAP_OBJECT_ORIGIN: (1.0, 0.85, 0.1, 1.0),
    SNAP_BOUNDS_CENTER: (1.0, 0.85, 0.1, 1.0),
    SNAP_CURVE_HANDLE: (1.0, 0.45, 1.0, 1.0),
}


def snap_color_for_type(snap_type, default=(0.2, 1.0, 0.2, 1.0)):
    return SNAP_TYPE_COLORS.get(str(snap_type or ''), default)


def snap_color_for_candidate(snap, default=(0.2, 1.0, 0.2, 1.0)):
    if snap is None:
        return default
    return snap_color_for_type(getattr(snap, 'type', None), default=default)


TYPE_PRIORITY = {
    SNAP_VERTEX: 0,
    SNAP_CURVE_POINT: 0,
    SNAP_EDGE_MID: 1,
    SNAP_EDGE_POINT: 2,
    SNAP_FACE_CENTER: 3,
    SNAP_OBJECT_ORIGIN: 4,
    SNAP_BOUNDS_CENTER: 5,
    SNAP_GUIDE_POINT: 0,
    SNAP_GUIDE_LINE: 1,
    SNAP_CURVE_HANDLE: 6,
}


@dataclass
class SUSnapCandidate:
    type: str
    world: Vector
    obj_name: str = ""
    element_index: int = -1
    label: str = ""
    screen_distance: float = 999999.0
    screen_position: object = None
    priority: int = 99

    def display_label(self):
        if self.label:
            base = self.label
        else:
            base = {
                SNAP_VERTEX: "顶点",
                SNAP_EDGE_MID: "边中点",
                SNAP_EDGE_POINT: "边上点",
                SNAP_FACE_CENTER: "面中心",
                SNAP_OBJECT_ORIGIN: "对象原点",
                SNAP_BOUNDS_CENTER: "包围盒中心",
                SNAP_CURVE_POINT: "曲线锚点",
                SNAP_CURVE_HANDLE: "曲线手柄",
                SNAP_GUIDE_POINT: "参考点",
                SNAP_GUIDE_LINE: "参考线",
            }.get(self.type, self.type)

        if self.obj_name:
            return f"{base} | {self.obj_name}"

        return base


class SUSnapEngine:
    """
    统一吸附引擎。

    基础用法：
        engine = SUSnapEngine()
        snap = engine.find_nearest(context, (event.mouse_region_x, event.mouse_region_y))
        if snap:
            p = snap.world

    推荐新用法：
        engine = make_default_snap_engine(context)
    """

    def __init__(
        self,
        pixel_radius=DEFAULT_PIXEL_RADIUS,

        use_vertices=True,
        use_edge_midpoints=True,
        use_edge_points=True,
        use_face_centers=True,
        use_object_origin=True,
        use_bounds_center=True,

        use_curve_points=True,
        use_curve_handles=False,

        include_hidden=False,
        include_unselectable=False,

        max_face_centers_per_object=2000,
        max_edge_midpoints_per_object=5000,
        max_edge_points_per_object=5000,
        max_vertices_per_object=10000,

        priority_bias_pixels=3.0,
    ):
        self.pixel_radius = float(pixel_radius)

        self.use_vertices = bool(use_vertices)
        self.use_edge_midpoints = bool(use_edge_midpoints)
        self.use_edge_points = bool(use_edge_points)
        self.use_face_centers = bool(use_face_centers)
        self.use_object_origin = bool(use_object_origin)
        self.use_bounds_center = bool(use_bounds_center)

        self.use_curve_points = bool(use_curve_points)
        self.use_curve_handles = bool(use_curve_handles)

        self.include_hidden = bool(include_hidden)
        self.include_unselectable = bool(include_unselectable)

        self.max_face_centers_per_object = int(max_face_centers_per_object)
        self.max_edge_midpoints_per_object = int(max_edge_midpoints_per_object)
        self.max_edge_points_per_object = int(max_edge_points_per_object)
        self.max_vertices_per_object = int(max_vertices_per_object)

        # 优先级偏置：每差一个 priority，相当于增加若干像素惩罚。
        self.priority_bias_pixels = float(priority_bias_pixels)

    # ------------------------------------------------------------------
    # Settings
    # ------------------------------------------------------------------

    @classmethod
    def from_context(cls, context, pixel_radius=None):
        """
        从 WindowManager 读取全局吸附设置。
        如果没有设置，则使用默认值。
        """
        wm = getattr(context, "window_manager", None)

        def get_bool(key, default):
            try:
                return bool(wm.get(key, default))
            except Exception:
                return default

        def get_float(key, default):
            try:
                return float(wm.get(key, default))
            except Exception:
                return default

        radius = pixel_radius
        if radius is None:
            radius = get_float("su_snap_pixel_radius", DEFAULT_PIXEL_RADIUS)

        return cls(
            pixel_radius=radius,
            use_vertices=get_bool("su_snap_use_vertices", True),
            use_edge_midpoints=get_bool("su_snap_use_edge_midpoints", True),
            use_edge_points=get_bool("su_snap_use_edge_points", True),
            use_face_centers=get_bool("su_snap_use_face_centers", True),
            use_object_origin=get_bool("su_snap_use_object_origin", True),
            use_bounds_center=get_bool("su_snap_use_bounds_center", True),
            use_curve_points=get_bool("su_snap_use_curve_points", True),
            use_curve_handles=get_bool("su_snap_use_curve_handles", False),
        )

    # ------------------------------------------------------------------
    # Visibility
    # ------------------------------------------------------------------

    def _object_usable(self, obj):
        if obj is None:
            return False

        # Guide objects are rendered as helper mesh bars, but their actual
        # snapping is handled explicitly by _guide_candidates().  Skipping them
        # here prevents guide display geometry from becoming normal mesh snap
        # points and keeps guide snapping SU-like: endpoint + closest point on
        # the guide line.
        try:
            from .guides import is_guide_object
            if is_guide_object(obj):
                return False
        except Exception:
            pass

        if not self.include_hidden:
            try:
                if obj.hide_get() or obj.hide_viewport:
                    return False
            except Exception:
                pass

        if not self.include_unselectable:
            try:
                if obj.hide_select:
                    return False
            except Exception:
                pass

        return obj.type in {"MESH", "CURVE"}

    def iter_scene_objects(self, context):
        try:
            for obj in context.scene.objects:
                if self._object_usable(obj):
                    yield obj
        except Exception:
            return

    # ------------------------------------------------------------------
    # Candidate collection
    # ------------------------------------------------------------------

    def _make_candidate(self, snap_type, world, obj_name="", element_index=-1, label=""):
        return SUSnapCandidate(
            type=snap_type,
            world=world.copy(),
            obj_name=obj_name,
            element_index=element_index,
            label=label,
            priority=TYPE_PRIORITY.get(snap_type, 99),
        )

    def collect_candidates(self, context, mouse_xy=None):
        """
        收集候选点。
        如果 mouse_xy 不为 None，则会额外计算边上最近点。
        """
        candidates = []

        for obj in self.iter_scene_objects(context):
            if obj.type == "MESH":
                candidates.extend(self._mesh_candidates(context, obj, mouse_xy))
            elif obj.type == "CURVE":
                candidates.extend(self._curve_candidates(obj))

        # SU guide entities live in a dedicated collection and may be hidden from
        # normal selection.  They are collected explicitly so guide snapping works
        # even when guide objects are not part of the user's modeling selection.
        try:
            candidates.extend(self._guide_candidates(context, mouse_xy))
        except Exception:
            pass

        return candidates


    def _closest_guide_point_to_mouse(self, context, start, end, mouse_xy):
        """Return (world, t, screen, dist) for the guide point closest to mouse.

        Use several strategies and keep the visually closest one. This makes
        guide snapping usable both close-up and far away, including cases where
        guide endpoints project off screen.
        """
        a = Vector(start)
        b = Vector(end)
        ab = b - a
        if ab.length_squared <= 1e-12:
            screen = self._screen_pos(context, a)
            return a.copy(), 0.0, screen, self._screen_distance(screen, mouse_xy)

        candidates = []

        def add(world, t):
            try:
                world = Vector(world)
                screen = self._screen_pos(context, world)
                dist = self._screen_distance(screen, mouse_xy)
                if dist is not None:
                    candidates.append((world, float(t), screen, dist))
            except Exception:
                pass

        # 1) Screen-space closest point: best match to what the user sees.
        try:
            s0 = self._screen_pos(context, a)
            s1 = self._screen_pos(context, b)
            if s0 is not None and s1 is not None:
                nearest_screen, t, dist = self._closest_point_on_screen_segment(s0, s1, mouse_xy)
                if dist is not None:
                    t = max(0.0, min(1.0, float(t)))
                    add(a.lerp(b, t), t)
        except Exception:
            pass

        # 2) Ray projected to the guide's Z plane, then onto the real 3D guide.
        try:
            ro = region_2d_to_origin_3d(context.region, context.region_data, mouse_xy)
            rd = region_2d_to_vector_3d(context.region, context.region_data, mouse_xy).normalized()
            z = (a.z + b.z) * 0.5
            if abs(float(rd.z)) > 1e-9:
                t_ray = (z - ro.z) / rd.z
                if t_ray >= 0.0:
                    plane_point = ro + rd * t_ray
                    t = (plane_point - a).dot(ab) / ab.length_squared
                    t = max(0.0, min(1.0, float(t)))
                    add(a + ab * t, t)
        except Exception:
            pass

        # 3) Closest points between mouse ray and guide line.
        try:
            ro = region_2d_to_origin_3d(context.region, context.region_data, mouse_xy)
            rd = region_2d_to_vector_3d(context.region, context.region_data, mouse_xy).normalized()
            u = rd
            v = ab
            w0 = ro - a
            b_dot = u.dot(v)
            c_dot = v.length_squared
            d_dot = u.dot(w0)
            e_dot = v.dot(w0)
            denom = c_dot - b_dot * b_dot
            if abs(denom) <= 1e-12:
                t = e_dot / c_dot
            else:
                t = (e_dot - b_dot * d_dot) / denom
            t = max(0.0, min(1.0, float(t)))
            add(a + v * t, t)
        except Exception:
            pass

        if not candidates:
            return None, 0.0, None, None
        candidates.sort(key=lambda item: item[3])
        return candidates[0]

    def _guide_candidates(self, context, mouse_xy=None):
        out = []
        try:
            from .guides import iter_guide_objects, guide_line_points
        except Exception:
            return out

        # Make guide-line acquisition a little more generous than ordinary
        # vertex snapping. Guides are visual construction aids; close-up views
        # should not require the mouse to be exactly on a single-pixel line.
        guide_radius = max(float(self.pixel_radius) * 2.25, 72.0)

        for obj in iter_guide_objects(context) or []:
            start, end = guide_line_points(obj)
            if start is None or end is None:
                continue

            out.append(self._make_candidate(
                SNAP_GUIDE_POINT,
                start,
                getattr(obj, "name", ""),
                0,
                "参考线端点"
            ))
            out.append(self._make_candidate(
                SNAP_GUIDE_POINT,
                end,
                getattr(obj, "name", ""),
                1,
                "参考线端点"
            ))

            if mouse_xy is None:
                continue

            world, t, nearest_screen, dist = self._closest_guide_point_to_mouse(context, start, end, mouse_xy)
            if world is None or dist is None or dist > guide_radius:
                continue

            c = self._make_candidate(
                SNAP_GUIDE_LINE,
                world,
                getattr(obj, "name", ""),
                -1,
                "参考线"
            )
            c.screen_distance = dist
            c.screen_position = nearest_screen
            out.append(c)

        return out

    def _object_origin_candidate(self, obj):
        return self._make_candidate(
            SNAP_OBJECT_ORIGIN,
            obj.matrix_world.translation.copy(),
            obj.name,
            -1,
            "对象原点"
        )

    def _bounds_center_candidate(self, obj):
        try:
            mw = obj.matrix_world
            pts = [mw @ Vector(corner) for corner in obj.bound_box]

            if not pts:
                return None

            min_v = Vector((
                min(p.x for p in pts),
                min(p.y for p in pts),
                min(p.z for p in pts),
            ))
            max_v = Vector((
                max(p.x for p in pts),
                max(p.y for p in pts),
                max(p.z for p in pts),
            ))

            return self._make_candidate(
                SNAP_BOUNDS_CENTER,
                (min_v + max_v) * 0.5,
                obj.name,
                -1,
                "包围盒中心"
            )
        except Exception:
            return None

    def _mesh_candidates(self, context, obj, mouse_xy=None):
        out = []
        mw = obj.matrix_world
        data = obj.data

        if self.use_object_origin:
            out.append(self._object_origin_candidate(obj))

        if self.use_bounds_center:
            c = self._bounds_center_candidate(obj)
            if c:
                out.append(c)

        if self.use_vertices:
            try:
                count = min(len(data.vertices), self.max_vertices_per_object)
                for i in range(count):
                    v = data.vertices[i]
                    out.append(self._make_candidate(
                        SNAP_VERTEX,
                        mw @ v.co,
                        obj.name,
                        i,
                        "顶点"
                    ))
            except Exception:
                pass

        if self.use_edge_midpoints:
            try:
                count = min(len(data.edges), self.max_edge_midpoints_per_object)
                for i in range(count):
                    e = data.edges[i]
                    v0 = data.vertices[e.vertices[0]].co
                    v1 = data.vertices[e.vertices[1]].co
                    out.append(self._make_candidate(
                        SNAP_EDGE_MID,
                        mw @ ((v0 + v1) * 0.5),
                        obj.name,
                        i,
                        "边中点"
                    ))
            except Exception:
                pass

        if self.use_edge_points and mouse_xy is not None:
            try:
                out.extend(self._mesh_edge_point_candidates(context, obj, mouse_xy))
            except Exception:
                pass

        if self.use_face_centers:
            try:
                count = min(len(data.polygons), self.max_face_centers_per_object)
                for i in range(count):
                    p = data.polygons[i]
                    out.append(self._make_candidate(
                        SNAP_FACE_CENTER,
                        mw @ p.center,
                        obj.name,
                        i,
                        "面中心"
                    ))
            except Exception:
                pass

        return out

    def _mesh_edge_point_candidates(self, context, obj, mouse_xy):
        """
        计算鼠标到每条 Mesh 边的屏幕最近点。
        返回若干 EDGE_POINT 候选。
        """
        out = []
        mw = obj.matrix_world
        data = obj.data
        count = min(len(data.edges), self.max_edge_points_per_object)

        for i in range(count):
            e = data.edges[i]
            v0 = mw @ data.vertices[e.vertices[0]].co
            v1 = mw @ data.vertices[e.vertices[1]].co

            s0 = self._screen_pos(context, v0)
            s1 = self._screen_pos(context, v1)

            if s0 is None or s1 is None:
                continue

            nearest_screen, t, dist = self._closest_point_on_screen_segment(s0, s1, mouse_xy)

            if dist is None:
                continue

            if dist > self.pixel_radius:
                continue

            # 避免和顶点吸附抢得太厉害，靠近端点时交给顶点。
            if t <= 0.04 or t >= 0.96:
                continue

            world = v0.lerp(v1, t)
            c = self._make_candidate(
                SNAP_EDGE_POINT,
                world,
                obj.name,
                i,
                "边上点"
            )
            c.screen_distance = dist
            c.screen_position = nearest_screen
            out.append(c)

        return out

    def _curve_candidates(self, obj):
        out = []
        mw = obj.matrix_world
        data = obj.data

        if self.use_object_origin:
            out.append(self._object_origin_candidate(obj))

        if self.use_bounds_center:
            c = self._bounds_center_candidate(obj)
            if c:
                out.append(c)

        if not self.use_curve_points and not self.use_curve_handles:
            return out

        try:
            index = 0

            for spline in data.splines:
                if spline.type == 'BEZIER':
                    for bp in spline.bezier_points:
                        if self.use_curve_points:
                            out.append(self._make_candidate(
                                SNAP_CURVE_POINT,
                                mw @ bp.co,
                                obj.name,
                                index,
                                "曲线锚点"
                            ))

                        if self.use_curve_handles:
                            out.append(self._make_candidate(
                                SNAP_CURVE_HANDLE,
                                mw @ bp.handle_left,
                                obj.name,
                                index,
                                "曲线左手柄"
                            ))
                            out.append(self._make_candidate(
                                SNAP_CURVE_HANDLE,
                                mw @ bp.handle_right,
                                obj.name,
                                index,
                                "曲线右手柄"
                            ))

                        index += 1

                elif spline.type in {'POLY', 'NURBS'}:
                    for p in spline.points:
                        if self.use_curve_points:
                            out.append(self._make_candidate(
                                SNAP_CURVE_POINT,
                                mw @ Vector((p.co.x, p.co.y, p.co.z)),
                                obj.name,
                                index,
                                "曲线点"
                            ))
                        index += 1

        except Exception:
            pass

        return out

    # ------------------------------------------------------------------
    # Screen helpers
    # ------------------------------------------------------------------

    def _screen_pos(self, context, world):
        try:
            return location_3d_to_region_2d(context.region, context.region_data, world)
        except Exception:
            return None

    def _screen_distance(self, screen_pos, mouse_xy):
        if screen_pos is None:
            return None

        dx = float(screen_pos.x) - float(mouse_xy[0])
        dy = float(screen_pos.y) - float(mouse_xy[1])
        return (dx * dx + dy * dy) ** 0.5

    def _closest_point_on_screen_segment(self, s0, s1, mouse_xy):
        """
        返回屏幕线段 s0-s1 上距离 mouse 最近的点、参数 t、距离。
        """
        try:
            ax, ay = float(s0.x), float(s0.y)
            bx, by = float(s1.x), float(s1.y)
            mx, my = float(mouse_xy[0]), float(mouse_xy[1])

            abx = bx - ax
            aby = by - ay
            denom = abx * abx + aby * aby

            if denom <= 1e-12:
                dx = mx - ax
                dy = my - ay
                return s0, 0.0, (dx * dx + dy * dy) ** 0.5

            t = ((mx - ax) * abx + (my - ay) * aby) / denom
            t = max(0.0, min(1.0, t))

            px = ax + abx * t
            py = ay + aby * t

            dx = mx - px
            dy = my - py
            dist = (dx * dx + dy * dy) ** 0.5

            class _P:
                pass

            p = _P()
            p.x = px
            p.y = py
            return p, t, dist

        except Exception:
            return None, 0.0, None

    # ------------------------------------------------------------------
    # Nearest search
    # ------------------------------------------------------------------

    def _candidate_score(self, candidate):
        """
        屏幕距离 + 优先级偏置。
        """
        return candidate.screen_distance + candidate.priority * self.priority_bias_pixels

    def find_nearest(self, context, mouse_xy, candidates=None):
        if candidates is None:
            candidates = self.collect_candidates(context, mouse_xy=mouse_xy)

        best = None
        best_score = self.pixel_radius + 999.0

        for c in candidates:
            if c.screen_distance < 999999.0:
                dist = c.screen_distance
                screen_pos = c.screen_position
            else:
                screen_pos = self._screen_pos(context, c.world)
                dist = self._screen_distance(screen_pos, mouse_xy)

            if dist is None:
                continue

            if dist > self.pixel_radius:
                continue

            c.screen_distance = dist
            c.screen_position = screen_pos
            c.priority = TYPE_PRIORITY.get(c.type, 99)

            score = self._candidate_score(c)

            if score < best_score:
                best = c
                best_score = score

        return best

    def snap_or_none(self, context, mouse_xy):
        return self.find_nearest(context, mouse_xy)

    def snap_world_or_none(self, context, mouse_xy):
        c = self.find_nearest(context, mouse_xy)
        return c.world if c else None


def make_default_snap_engine(context=None, pixel_radius=None):
    if context is not None:
        return SUSnapEngine.from_context(context, pixel_radius=pixel_radius)

    return SUSnapEngine(pixel_radius=pixel_radius or DEFAULT_PIXEL_RADIUS)
