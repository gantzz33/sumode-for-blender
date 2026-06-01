
# su_modeling_mode/tools/pushpull_tool.py
# -*- coding: utf-8 -*-
"""
SU Push/Pull Tool V14.6 Hybrid

本版以用户提供的功能最全 V14 版本为基础：
- 保留 V14 参考面吸附 / 贯穿吸附 / 数字输入 / Overlay；
- 贯穿开洞路径使用 core.mesh_ops 的 V12 拓扑开洞逻辑；
- 普通非贯穿推拉优先使用 CSG / Boolean 安全底层，保留前序稳定性修复。


新增：
1. 参考面 / 参考轴向吸附：
   - V14 提高灵敏度：中心、轮廓、顶点都可触发参考面吸附；
   - 推拉一个面时，鼠标靠近另一个几何体的面；
   - 工具会计算“当前推拉面”沿自身法线方向移动到“参考面同轴位置”的距离；
   - 适用于 X / Y / Z 方向以及任意法线方向；
   - HUD 显示：参考吸附: 面 / X/Y/Z 位置；
   - 3D Overlay 高亮参考面轮廓。
2. 保留已有贯穿吸附：
   - 子面反向推拉接近背面时自动贯穿。
3. 保留数字输入：
   - 输入 mm 后 Enter / 左键确认。
4. v1.2.5 增加双击重复上一次推拉距离（SketchUp Double-Click Action）。
5. 几何执行仍通过 pushpull_ops 路由；v1.5.13 恢复发行版 split-side 几何路线。

交互：
- 第一次点击：选择要推拉的面；
- 移动鼠标：预览距离；
- 鼠标靠近其他面：自动参考吸附；
- 输入数字：精确距离，优先级最高；
- 第二次点击 / Enter：确认。
"""

import math
import time
import bpy
from bpy_extras import view3d_utils
from mathutils import Vector
from bpy_extras.view3d_utils import (
    region_2d_to_origin_3d,
    region_2d_to_vector_3d,
    location_3d_to_region_2d,
)

from .base_tool import SUBaseTool
from ..core.overlay_renderer import GhostRenderer
from ..core.hud import draw_hud
from ..core.numeric_input import NumericInput
from ..core.snap_engine import (
    make_default_snap_engine,
    snap_color_for_candidate,
    SNAP_OBJECT_ORIGIN,
    SNAP_VERTEX,
    SNAP_EDGE_MID,
    SNAP_FACE_CENTER,
)
try:
    from ..preferences import format_length_value
except Exception:
    format_length_value = None
from ..core.pushpull_ops import execute_pushpull as execute_pushpull_operation

try:
    from ..core import interaction_logger
except Exception:
    interaction_logger = None
from ..core.fsm import SUStateMachine, STATE_IDLE, STATE_HOVER, STATE_DRAGGING, STATE_TYPING, STATE_CONFIRMING


# 推拉基本参数
MIN_DISTANCE = 0.0005

# 鼠标靠近参考面时触发“参考平面对齐吸附”
REFERENCE_FACE_PICK_PX = 72.0

# 贯穿吸附灵敏度
THROUGH_SNAP_SCREEN_PX = 96.0
THROUGH_SNAP_DISTANCE_RATIO = 0.28
THROUGH_SNAP_MIN_M = 0.08

# WindowManager 上次距离，保留给后续可选功能
LAST_DISTANCE_KEY = "su_pushpull_last_distance_m"
LAST_DISTANCE_VECTOR_KEY = "su_pushpull_last_vector_m"
COPY_MODE_KEY = "su_pushpull_copy_mode"
CTRL_TOGGLE_EVENTS = {"LEFT_CTRL", "RIGHT_CTRL", "CTRL"}
SPECIAL_SNAP_STRONG_PX = 20.0
SPECIAL_SNAP_DISTANCE_RATIO = 0.35
SPECIAL_SNAP_DISTANCE_MIN_M = 0.12
SPECIAL_SNAP_DISTANCE_MAX_M = 1.5


class SUPushPullTool(SUBaseTool):
    bl_idname = "su_mode.pushpull_tool"
    bl_label = "SU Push/Pull Tool"

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def reset_tool(self, context):
        self.clicks = 0
        if not hasattr(self, "ctrl_copy_toggled"):
            try:
                self.ctrl_copy_toggled = bool(context.window_manager.get(COPY_MODE_KEY, False))
            except Exception:
                self.ctrl_copy_toggled = False
        if not hasattr(self, "fsm"):
            self.fsm = SUStateMachine(initial_state=STATE_IDLE)
        else:
            self.fsm.reset()

        self.hit_obj = None
        self.hit_face_index = -1
        self.hit_location = None
        self.hit_normal_world = None
        self.hit_face_world = []
        self.current_snap = None
        self._last_snap_log_key = None
        self._last_distance_log_time = 0.0
        self.mouse_x = 40
        self.mouse_y = 80

        self.start_obj = None
        self.start_face_index = -1
        self.start_location = None
        self.start_face_center = None
        self.start_mouse_region = None
        self.start_axis_screen = None
        self.start_normal_world = None
        self.start_face_world = []

        self.current_distance = 0.0
        self.final_distance = 0.0
        self.ctrl_copy_mode = bool(getattr(self, "ctrl_copy_toggled", False))

        self.through_distance = None
        self._sticky_through_snap = False

        self.reference_distance = None
        self.reference_label = ""
        self.reference_obj = None
        self.reference_face_index = -1
        self.reference_face_world = []
        self.reference_point = None

        self.num_input.buffer = ""
        self.num_input.is_active = False

        context.workspace.status_text_set("推拉工具：悬停面并点击")

    def on_invoke(self, context, event):
        self.renderer = GhostRenderer()
        self.snap_engine = make_default_snap_engine(context, pixel_radius=34.0)
        self.num_input = NumericInput()
        self._set_cursor_for_mode(context)
        try:
            self.ctrl_copy_toggled = bool(context.window_manager.get(COPY_MODE_KEY, False))
        except Exception:
            self.ctrl_copy_toggled = False
        self.reset_tool(context)
        self._log(context, "invoke", {"event": self._event_payload(event)})
        return True

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _safe_normal(self, v):
        if v is None or v.length < 1e-9:
            return Vector((0, 0, 1))
        return v.normalized()

    def _remember_mouse(self, event):
        try:
            self.mouse_x = int(getattr(event, "mouse_region_x", self.mouse_x))
            self.mouse_y = int(getattr(event, "mouse_region_y", self.mouse_y))
        except Exception:
            pass

    def _set_cursor_for_mode(self, context):
        # Blender cannot expose SketchUp's coloured inference cursor directly.
        # Use the closest modal cursor and draw coloured inference marks in the
        # viewport/HUD.
        try:
            for cursor in ("CROSSHAIR", "MOVE_X", "DEFAULT"):
                try:
                    context.window.cursor_modal_set(cursor)
                    return
                except Exception:
                    continue
        except Exception:
            pass

    def _event_payload(self, event):
        if interaction_logger is not None:
            try:
                return interaction_logger.event_payload(event)
            except Exception:
                pass
        if event is None:
            return {}
        data = {}
        for name in ("type", "value", "ctrl", "shift", "alt", "oskey", "mouse_region_x", "mouse_region_y"):
            try:
                data[name] = getattr(event, name)
            except Exception:
                pass
        return data

    def _snap_key(self, snap):
        if snap is None:
            return None
        try:
            world = tuple(round(float(v), 5) for v in snap.world)
        except Exception:
            world = None
        return (getattr(snap, "type", ""), getattr(snap, "obj_name", ""), getattr(snap, "element_index", -1), world)

    def _state_payload(self):
        snap = getattr(self, "current_snap", None)
        try:
            final_distance = self._get_final_distance() if getattr(self, "clicks", 0) == 1 else None
        except Exception:
            final_distance = None
        return {
            "clicks": getattr(self, "clicks", None),
            "hit_obj": getattr(getattr(self, "hit_obj", None), "name", None),
            "hit_face_index": getattr(self, "hit_face_index", None),
            "start_obj": getattr(getattr(self, "start_obj", None), "name", None),
            "start_face_index": getattr(self, "start_face_index", None),
            "current_distance": getattr(self, "current_distance", None),
            "final_distance": final_distance,
            "through_distance": getattr(self, "through_distance", None),
            "reference_distance": getattr(self, "reference_distance", None),
            "reference_label": getattr(self, "reference_label", ""),
            "ctrl_copy_toggled": bool(getattr(self, "ctrl_copy_toggled", False)),
            "ctrl_copy_mode": bool(getattr(self, "ctrl_copy_mode", False)),
            "snap_type": getattr(snap, "type", None),
            "snap_label": snap.display_label() if snap else None,
            "snap_obj": getattr(snap, "obj_name", "") if snap else "",
            "snap_world": getattr(snap, "world", None),
        }

    def _log(self, context, action, data=None):
        if interaction_logger is None:
            return
        payload = {"state": self._state_payload()}
        if data:
            payload.update(data)
        try:
            interaction_logger.log(context, "pushpull_tool", action, payload)
        except Exception:
            pass

    def _maybe_log_snap_change(self, context):
        key = self._snap_key(getattr(self, "current_snap", None))
        if key == getattr(self, "_last_snap_log_key", None):
            return
        self._last_snap_log_key = key
        if self.current_snap is not None:
            self._log(context, "snap_changed", {
                "snap_type": getattr(self.current_snap, "type", None),
                "snap_label": self.current_snap.display_label(),
                "screen_distance": getattr(self.current_snap, "screen_distance", None),
                "world": getattr(self.current_snap, "world", None),
                "obj_name": getattr(self.current_snap, "obj_name", ""),
            })
        else:
            self._log(context, "snap_cleared")

    def _maybe_log_drag_distance(self, context):
        now = time.monotonic()
        if now - getattr(self, "_last_distance_log_time", 0.0) < 0.18:
            return
        self._last_distance_log_time = now
        self._log(context, "drag_distance", {
            "current_distance": getattr(self, "current_distance", None),
            "final_distance": self._get_final_distance(),
            "sticky_through": bool(getattr(self, "_sticky_through_snap", False)),
        })

    def _screen_pos(self, context, world):
        try:
            return location_3d_to_region_2d(context.region, context.region_data, world)
        except Exception:
            return None

    def _screen_distance(self, screen_pos, mouse_xy):
        if screen_pos is None:
            return None
        try:
            dx = float(screen_pos.x) - float(mouse_xy[0])
            dy = float(screen_pos.y) - float(mouse_xy[1])
            return (dx * dx + dy * dy) ** 0.5
        except Exception:
            return None

    def _prefer_snap(self, current, candidate):
        if candidate is None:
            return current
        if current is None:
            return candidate
        try:
            c_dist = float(getattr(current, "screen_distance", 999999.0))
            n_dist = float(getattr(candidate, "screen_distance", 999999.0))
            c_pri = int(getattr(current, "priority", 99))
            n_pri = int(getattr(candidate, "priority", 99))
            return candidate if (n_dist + n_pri * 3.0) <= (c_dist + c_pri * 3.0) else current
        except Exception:
            return current

    def _world_origin_snap(self, context, mouse_xy, radius_px=None):
        """Return a colored snap candidate for the global XYZ origin."""
        try:
            engine = getattr(self, "snap_engine", None)
            if engine is None:
                return None
            world = Vector((0.0, 0.0, 0.0))
            screen = self._screen_pos(context, world)
            dist = self._screen_distance(screen, mouse_xy)
            if dist is None:
                return None
            if radius_px is None:
                radius_px = max(float(getattr(engine, "pixel_radius", 34.0)) * 1.5, 42.0)
            if dist > float(radius_px):
                return None
            c = engine._make_candidate(SNAP_OBJECT_ORIGIN, world, "", -9999, "世界原点")
            c.screen_distance = dist
            c.screen_position = screen
            c.priority = 0
            return c
        except Exception:
            return None

    def _find_special_snap(self, context, event):
        """Find SU-style special points for hover feedback and push/pull alignment."""
        try:
            self._remember_mouse(event)
            engine = getattr(self, "snap_engine", None)
            if engine is None:
                return None
            mouse_xy = (getattr(event, "mouse_region_x", self.mouse_x), getattr(event, "mouse_region_y", self.mouse_y))
            snap = engine.find_nearest(context, mouse_xy)
            snap = self._prefer_snap(snap, self._world_origin_snap(context, mouse_xy))
            return snap
        except Exception:
            return None

    def _snap_color(self, snap):
        return snap_color_for_candidate(snap, default=(0.2, 1.0, 0.2, 1.0))

    def _draw_cross(self, point, size=0.11, color=(0.2, 1.0, 0.2, 1.0), width=4.0):
        if not hasattr(self, "renderer") or point is None:
            return
        p = Vector(point)
        axes = (
            Vector((size, 0, 0)),
            Vector((0, size, 0)),
            Vector((0, 0, size)),
        )
        for axis in axes:
            self.renderer.draw_2d_lines([p - axis, p + axis], color=color, line_width=width)

    def _is_ctrl_toggle_event(self, event):
        return getattr(event, "value", "") == "PRESS" and getattr(event, "type", "") in CTRL_TOGGLE_EVENTS

    def _toggle_ctrl_copy_mode(self, context):
        self.ctrl_copy_toggled = not bool(getattr(self, "ctrl_copy_toggled", False))
        self.ctrl_copy_mode = bool(self.ctrl_copy_toggled)
        try:
            context.window_manager[COPY_MODE_KEY] = bool(self.ctrl_copy_toggled)
        except Exception:
            pass
        suffix = "开：保留起始面 / 生成分段线" if self.ctrl_copy_toggled else "关：默认拉伸相邻面"
        try:
            context.workspace.status_text_set(f"推拉 Ctrl 复制模式 {suffix}")
        except Exception:
            pass
        self._set_cursor_for_mode(context)
        self._log(context, "ctrl_copy_toggled", {"enabled": bool(self.ctrl_copy_toggled)})
        return True

    def _snap_normal_to_axis(self, normal_world, tolerance=0.0008):
        """Treat tiny CSG/BMesh drift as a clean global axis direction."""
        n = self._safe_normal(normal_world)
        comps = [abs(n.x), abs(n.y), abs(n.z)]
        axis = max(range(3), key=lambda i: comps[i])
        if comps[axis] < 1.0 - tolerance:
            return n
        other = [i for i in range(3) if i != axis]
        if any(comps[i] > tolerance for i in other):
            return n
        sign = 1.0 if (n.x, n.y, n.z)[axis] >= 0.0 else -1.0
        if axis == 0:
            return Vector((sign, 0.0, 0.0))
        if axis == 1:
            return Vector((0.0, sign, 0.0))
        return Vector((0.0, 0.0, sign))

    def _face_world_vertices(self, obj, face_index):
        if not obj or obj.type != "MESH":
            return []
        mesh = obj.data
        if face_index < 0 or face_index >= len(mesh.polygons):
            return []
        poly = mesh.polygons[face_index]
        return [obj.matrix_world @ mesh.vertices[i].co for i in poly.vertices]

    def _face_center_world(self, obj, face_index):
        pts = self._face_world_vertices(obj, face_index)
        if not pts:
            return None
        return sum(pts, Vector((0, 0, 0))) / len(pts)

    def _face_normal_world(self, obj, face_index):
        if not obj or obj.type != "MESH":
            return Vector((0, 0, 1))
        mesh = obj.data
        if face_index < 0 or face_index >= len(mesh.polygons):
            return Vector((0, 0, 1))
        return self._safe_normal(obj.matrix_world.to_3x3() @ mesh.polygons[face_index].normal)

    def _axis_label_from_normal(self, n):
        n = self._safe_normal(n)
        axes = [
            ("X", Vector((1, 0, 0))),
            ("Y", Vector((0, 1, 0))),
            ("Z", Vector((0, 0, 1))),
        ]
        best = max(axes, key=lambda item: abs(n.dot(item[1])))
        if abs(n.dot(best[1])) > 0.92:
            return best[0]
        return "法线"

    def _ray_from_mouse(self, context, event):
        mouse = (event.mouse_region_x, event.mouse_region_y)
        ro = region_2d_to_origin_3d(context.region, context.region_data, mouse)
        rd = region_2d_to_vector_3d(context.region, context.region_data, mouse).normalized()
        return ro, rd

    def _ray_cast_face(self, context, event):
        ro, rd = self._ray_from_mouse(context, event)
        depsgraph = context.evaluated_depsgraph_get()
        hit, loc, normal, index, obj, matrix = context.scene.ray_cast(depsgraph, ro, rd)

        if hit and obj and obj.type == "MESH" and index >= 0:
            normal_world = self._face_normal_world(obj, index)
            return obj, index, loc, normal_world

        return None, -1, None, None

    def _world_to_screen(self, context, p_world):
        p2 = location_3d_to_region_2d(context.region, context.region_data, p_world)
        if p2 is None:
            return None
        return Vector((p2.x, p2.y))

    def _screen_dist_to_poly(self, context, event, pts):
        mouse = Vector((event.mouse_region_x, event.mouse_region_y))
        best = 1e9
        for p in pts:
            p2 = self._world_to_screen(context, p)
            if p2 is None:
                continue
            best = min(best, (mouse - p2).length)
        return best

    def _screen_dist_to_face_center(self, context, event, obj, face_index):
        c = self._face_center_world(obj, face_index)
        if c is None:
            return 1e9
        c2 = self._world_to_screen(context, c)
        if c2 is None:
            return 1e9
        mouse = Vector((event.mouse_region_x, event.mouse_region_y))
        return (mouse - c2).length

    def _screen_dist_to_segment_2d(self, p, a, b):
        ab = b - a
        if ab.length < 1e-9:
            return (p - a).length
        t = max(0.0, min(1.0, (p - a).dot(ab) / ab.dot(ab)))
        c = a + ab * t
        return (p - c).length

    def _screen_dist_to_face_outline(self, context, event, obj, face_index):
        pts = self._face_world_vertices(obj, face_index)
        if len(pts) < 2:
            return 1e9

        mouse = Vector((event.mouse_region_x, event.mouse_region_y))
        screen_pts = []

        for p in pts:
            p2 = self._world_to_screen(context, p)
            if p2 is None:
                return 1e9
            screen_pts.append(p2)

        best = 1e9
        for i in range(len(screen_pts)):
            a = screen_pts[i]
            b = screen_pts[(i + 1) % len(screen_pts)]
            best = min(best, self._screen_dist_to_segment_2d(mouse, a, b))

        return best

    def _screen_dist_to_face_any(self, context, event, obj, face_index):
        """
        参考面拾取灵敏度：
        - 面中心距离；
        - 面轮廓距离；
        - 面顶点距离；
        三者取最小值。
        """
        center_d = self._screen_dist_to_face_center(context, event, obj, face_index)
        outline_d = self._screen_dist_to_face_outline(context, event, obj, face_index)

        pts = self._face_world_vertices(obj, face_index)
        vertex_d = self._screen_dist_to_poly(context, event, pts) if pts else 1e9

        return min(center_d, outline_d, vertex_d)

    # ------------------------------------------------------------------
    # Hover / select
    # ------------------------------------------------------------------

    def _update_hover(self, context, event):
        self._remember_mouse(event)
        obj, face_index, loc, normal = self._ray_cast_face(context, event)

        self.hit_obj = obj
        self.hit_face_index = face_index
        self.hit_location = loc
        self.hit_normal_world = normal
        self.hit_face_world = self._face_world_vertices(obj, face_index) if obj else []
        self.current_snap = self._find_special_snap(context, event)
        self._maybe_log_snap_change(context)

    def _begin_push_pull(self, context, event):
        self._update_hover(context, event)

        if not self.hit_obj or self.hit_face_index < 0:
            return False

        self.start_obj = self.hit_obj
        self.start_face_index = self.hit_face_index
        self.start_location = self.hit_location
        self.start_normal_world = self._snap_normal_to_axis(self.hit_normal_world)
        self.start_face_world = self.hit_face_world[:]
        self.start_face_center = self._face_center_world(self.start_obj, self.start_face_index)

        if self.start_face_center is None:
            self.start_face_center = self.start_location

        self.start_mouse_region = Vector((event.mouse_region_x, event.mouse_region_y))
        self.start_axis_screen = self._screen_axis_for_normal(context, self.start_face_center, self.start_normal_world)

        self.current_distance = 0.0
        self.final_distance = 0.0
        self.ctrl_copy_mode = bool(getattr(self, "ctrl_copy_toggled", False) or getattr(event, "ctrl", False))

        self._calc_through_distance(context)
        self._clear_reference_snap()

        self.clicks = 1
        context.workspace.status_text_set("推拉：移动鼠标 | 点击 Ctrl 切换复制/分段 | 输入距离")
        self._log(context, "begin", {
            "event": self._event_payload(event),
            "obj": getattr(self.start_obj, "name", None),
            "face_index": self.start_face_index,
            "normal_world": self.start_normal_world,
            "face_center": self.start_face_center,
            "ctrl_copy_mode": bool(self.ctrl_copy_mode),
        })
        return True

    # ------------------------------------------------------------------
    # Distance math
    # ------------------------------------------------------------------

    def _screen_axis_for_normal(self, context, center, normal):
        try:
            region = context.region
            rv3d = context.region_data
            p0 = view3d_utils.location_3d_to_region_2d(region, rv3d, center)
            p1 = view3d_utils.location_3d_to_region_2d(region, rv3d, center + normal.normalized())
            if p0 is None or p1 is None:
                return None
            axis = Vector((p1.x - p0.x, p1.y - p0.y))
            if axis.length < 1e-5:
                return None
            return axis.normalized()
        except Exception:
            return None

    def _screen_distance_hint(self, event):
        """Signed screen-space distance hint along the projected push axis."""
        try:
            if self.start_mouse_region is None or self.start_axis_screen is None:
                return None
            delta = Vector((event.mouse_region_x, event.mouse_region_y)) - self.start_mouse_region
            # 100px ~= 1 Blender meter gives a predictable fallback when the
            # camera ray/axis closest-point math becomes poorly conditioned.
            return delta.dot(self.start_axis_screen) / 100.0
        except Exception:
            return None

    def _mouse_distance_along_normal(self, context, event):
        """
        鼠标射线与“起点处沿法线的轴线”做最近点，
        直接得到沿法线方向的推拉距离。
        """
        if self.start_face_center is None or self.start_normal_world is None:
            return 0.0

        ro, rd = self._ray_from_mouse(context, event)
        a0 = self.start_face_center
        ad = self.start_normal_world.normalized()

        w0 = a0 - ro
        A = ad.dot(ad)
        B = ad.dot(rd)
        C = rd.dot(rd)
        D = ad.dot(w0)
        E = rd.dot(w0)

        denom = A * C - B * B

        screen_hint = self._screen_distance_hint(event)

        if abs(denom) < 1e-8:
            # 视线几乎平行推拉轴时，退回面命中差
            obj, face_index, loc, normal = self._ray_cast_face(context, event)
            if loc is not None:
                hit_dist = (loc - self.start_face_center).dot(ad)
                if screen_hint is not None and abs(screen_hint) > abs(hit_dist):
                    return screen_hint
                return hit_dist
            if screen_hint is not None:
                return screen_hint
            return 0.0

        t = (B * E - C * D) / denom

        # Perspective closest-point math is good for magnitude but can report a
        # reversed sign when the ray crosses the axis behind the camera.  The
        # projected axis on screen is the user's visible intent: dragging along
        # the +normal projection means outward/positive, dragging opposite means
        # inward/negative.  Use it to stabilize the sign and as a fallback near
        # zero.  This fixes the common "outward drag became inward boolean cut"
        # failure mode.
        if screen_hint is not None and abs(screen_hint) > MIN_DISTANCE:
            if abs(t) < MIN_DISTANCE:
                return screen_hint
            if t * screen_hint < 0.0:
                return abs(t) if screen_hint > 0.0 else -abs(t)
            # If the closest-point value explodes because the ray is nearly
            # parallel to the axis, prefer the conservative screen hint.
            if abs(t) > max(10.0, abs(screen_hint) * 25.0):
                return screen_hint
        return t

    def _numeric_distance(self):
        if not (self.num_input.is_active and self.num_input.buffer):
            return None

        try:
            return self.num_input.parse_length(bpy.context)
        except Exception:
            return None

    def _get_final_distance(self):
        nd = self._numeric_distance()
        if nd is not None:
            # SketchUp-like behavior: when the user drags in one direction and
            # then types a positive value, keep the drag direction.
            try:
                if nd > 0 and self.current_distance < -MIN_DISTANCE:
                    return -nd
            except Exception:
                pass
            return nd
        if self.reference_distance is not None:
            return self.reference_distance
        if self._sticky_through_snap and self.through_distance is not None:
            return self.through_distance
        return self.current_distance

    # ------------------------------------------------------------------
    # Through snap
    # ------------------------------------------------------------------

    def _calc_through_distance(self, context):
        """
        计算沿反法线方向最近的背面距离，给贯穿吸附使用。
        """
        self.through_distance = None

        if not self.start_obj or self.start_face_index < 0 or self.start_face_center is None:
            return

        n = self.start_normal_world.normalized()
        best_dist = None

        for obj in context.scene.objects:
            if obj != self.start_obj or obj.type != "MESH":
                continue

            mesh = obj.data
            for poly in mesh.polygons:
                if poly.index == self.start_face_index:
                    continue

                fn = self._face_normal_world(obj, poly.index)
                # 背面大致反向
                if fn.dot(n) > -0.5:
                    continue

                center = self._face_center_world(obj, poly.index)
                if center is None:
                    continue

                # 背面在反法线方向
                dist = (center - self.start_face_center).dot(n)
                if dist >= -0.001:
                    continue

                abs_dist = abs(dist)
                if best_dist is None or abs_dist < best_dist:
                    best_dist = abs_dist

        if best_dist is not None:
            self.through_distance = -best_dist

    def _update_through_snap(self):
        if self.through_distance is None:
            self._sticky_through_snap = False
            return

        d = self.current_distance
        target = self.through_distance

        # 只在同方向接近时触发。若鼠标已经拖过背面，也像 SketchUp 一样
        # 锁到“受限/贯穿”位置，避免用户稍微拖过头后又退回普通内推。
        if d * target <= 0:
            self._sticky_through_snap = False
            return

        tolerance = max(THROUGH_SNAP_MIN_M, abs(target) * THROUGH_SNAP_DISTANCE_RATIO)
        overshot_back_face = target < 0.0 and d <= target
        if overshot_back_face or abs(d - target) <= tolerance:
            self._sticky_through_snap = True
        elif abs(d - target) > tolerance * 1.8:
            self._sticky_through_snap = False

    # ------------------------------------------------------------------
    # Reference face snap
    # ------------------------------------------------------------------

    def _clear_reference_snap(self):
        self.reference_distance = None
        self.reference_label = ""
        self.reference_obj = None
        self.reference_face_index = -1
        self.reference_face_world = []
        self.reference_point = None

    def _candidate_reference_faces(self, context):
        for obj in context.scene.objects:
            if not obj or obj.type != "MESH":
                continue
            try:
                if not obj.visible_get():
                    continue
            except Exception:
                pass

            mesh = obj.data
            for poly in mesh.polygons:
                if obj == self.start_obj and poly.index == self.start_face_index:
                    continue
                yield obj, poly.index

    def _find_reference_face_snap(self, context, event):
        """
        鼠标靠近另一个平行面时，将当前推拉面沿自身法线对齐到该参考面。

        SU 的推拉参考吸附不是用两个面中心“凑距离”，而是把正在移动
        的面放到参考面的同一平面坐标上。这里优先使用鼠标实际命中的点，
        若没有直接命中再用候选面的中心点。
        """
        self._clear_reference_snap()

        if self.start_face_center is None or self.start_normal_world is None:
            return

        n = self.start_normal_world.normalized()
        best = None

        def consider(obj, face_idx, ref_point=None, direct=False):
            nonlocal best
            if not obj or face_idx < 0:
                return
            if obj == self.start_obj and face_idx == self.start_face_index:
                return

            face_normal = self._face_normal_world(obj, face_idx)
            parallel = abs(face_normal.dot(n))
            # 官方行为强调与另一面平行对齐；非平行面不参与平面对齐，
            # 否则鼠标扫过侧面时会把 Z 向推拉错误吸到 X/Y 位置。
            if parallel < 0.86:
                return

            if ref_point is None:
                ref_point = self._face_center_world(obj, face_idx)
            if ref_point is None:
                return

            ref_dist = (ref_point - self.start_face_center).dot(n)
            if abs(ref_dist) <= MIN_DISTANCE:
                return

            dist_px = self._screen_dist_to_face_any(context, event, obj, face_idx)
            if direct:
                dist_px = min(dist_px, REFERENCE_FACE_PICK_PX * 0.35)
            if dist_px > REFERENCE_FACE_PICK_PX:
                return

            # 平行度越高越优先，其次才看屏幕距离。
            score = dist_px + (1.0 - parallel) * 80.0
            item = (score, dist_px, obj, face_idx, ref_point, ref_dist)
            if best is None or item[0] < best[0]:
                best = item

        # 优先直接 raycast 命中的参考面。
        obj, face_index, loc, normal = self._ray_cast_face(context, event)
        if obj and face_index >= 0:
            consider(obj, face_index, loc, direct=True)

        # 再扫描屏幕附近的平行面。
        for obj2, face_idx2 in self._candidate_reference_faces(context):
            consider(obj2, face_idx2, None, direct=False)

        if best is None:
            return

        _score, _dist_px, obj, face_idx, ref_point, ref_dist = best
        self.reference_distance = ref_dist
        self.reference_obj = obj
        self.reference_face_index = face_idx
        self.reference_face_world = self._face_world_vertices(obj, face_idx)
        self.reference_point = ref_point

        axis_label = self._axis_label_from_normal(n)
        self.reference_label = f"参考吸附: {axis_label}位置 / {obj.name}"

    def _find_special_point_snap(self, context, event):
        """Project a special snap point onto the active Push/Pull normal.

        v1.5.13 keeps the coloured inference feedback but prevents far-away
        point snaps from hijacking the push distance.  A point snap can drive
        the distance only when it is visually strong under the cursor or when
        its projected distance is close to the current drag distance.  This
        avoids the large ghost/overshoot planes seen in perspective mode while
        preserving SU-style endpoint/midpoint/face-center inference.
        """
        snap = self._find_special_snap(context, event)
        self.current_snap = snap
        self._maybe_log_snap_change(context)
        if snap is None or self.start_face_center is None or self.start_normal_world is None:
            return False

        try:
            n = self.start_normal_world.normalized()
            ref_dist = (Vector(snap.world) - self.start_face_center).dot(n)
        except Exception:
            return False

        if abs(ref_dist) <= MIN_DISTANCE:
            return False

        current = float(getattr(self, "current_distance", 0.0) or 0.0)
        screen_dist = float(getattr(snap, "screen_distance", 999999.0) or 999999.0)
        snap_type = getattr(snap, "type", None)

        # v1.5.16: EDGE_POINT is valuable as a cyan visual inference cue, but
        # it is a continuous point sliding along an edge.  Letting it drive the
        # Push/Pull distance produced arbitrary values such as -1.165 m in the
        # inward-first split-cube case, which then poisoned the second push with
        # non-SU diagonals.  Only discrete inference anchors may set distance;
        # edge-on-point remains display-only.
        distance_driving_types = {SNAP_VERTEX, SNAP_EDGE_MID, SNAP_FACE_CENTER, SNAP_OBJECT_ORIGIN}
        if snap_type not in distance_driving_types:
            self._log(context, "special_snap_rejected", {
                "reason": "continuous_edge_point_visual_only",
                "label": snap.display_label(),
                "snap_type": snap_type,
                "screen_distance": screen_dist,
                "ref_dist": ref_dist,
            })
            return False

        # Do not reverse an established drag direction.
        if abs(current) > MIN_DISTANCE and current * ref_dist < 0.0:
            self._log(context, "special_snap_rejected", {
                "reason": "direction_mismatch",
                "label": snap.display_label(),
                "ref_dist": ref_dist,
                "current_distance": current,
            })
            return False

        # Reference face alignment is more semantic than a generic point.  Only
        # a very strong point under the cursor should override it.
        if self.reference_distance is not None and screen_dist > SPECIAL_SNAP_STRONG_PX:
            self._log(context, "special_snap_rejected", {
                "reason": "reference_face_has_priority",
                "label": snap.display_label(),
                "screen_distance": screen_dist,
                "reference_distance": self.reference_distance,
            })
            return False

        # Prevent a weak snap from jumping the push to a distant object/origin
        # when the user is merely dragging in perspective.
        if screen_dist > SPECIAL_SNAP_STRONG_PX and abs(current) > MIN_DISTANCE:
            tolerance = min(
                SPECIAL_SNAP_DISTANCE_MAX_M,
                max(SPECIAL_SNAP_DISTANCE_MIN_M, abs(current) * SPECIAL_SNAP_DISTANCE_RATIO),
            )
            if abs(ref_dist - current) > tolerance:
                self._log(context, "special_snap_rejected", {
                    "reason": "distance_jump_guard",
                    "label": snap.display_label(),
                    "screen_distance": screen_dist,
                    "ref_dist": ref_dist,
                    "current_distance": current,
                    "tolerance": tolerance,
                })
                return False

        self.reference_distance = ref_dist
        self.reference_point = Vector(snap.world)
        self.reference_label = f"特殊点吸附: {snap.display_label()}"
        self._log(context, "special_snap_used", {
            "label": snap.display_label(),
            "snap_type": getattr(snap, "type", None),
            "screen_distance": screen_dist,
            "ref_dist": ref_dist,
        })
        return True


    # ------------------------------------------------------------------
    # Modal
    # ------------------------------------------------------------------

    def on_modal(self, context, event):
        if self._is_ctrl_toggle_event(event):
            self._toggle_ctrl_copy_mode(context)
            context.area.tag_redraw()
            return {'RUNNING_MODAL'}

        if self.clicks == 0:
            if event.type == "LEFTMOUSE" and getattr(event, "value", "") == "DOUBLE_CLICK":
                self._repeat_last_push_pull(context, event)
                self.reset_tool(context)
                context.area.tag_redraw()
                return {'RUNNING_MODAL'}
            if event.type == "MOUSEMOVE":
                self._update_hover(context, event)
                if hasattr(self, "fsm"):
                    self.fsm.transition_to(STATE_HOVER)
                context.area.tag_redraw()

        elif self.clicks == 1:
            if event.type in {"RET", "NUMPAD_ENTER"} and event.value == "PRESS":
                self.execute_push_pull(context)
                self.reset_tool(context)
                context.area.tag_redraw()
                return {'RUNNING_MODAL'}

            if self.num_input.handle_event(event):
                # 数字输入优先，不做参考吸附
                if hasattr(self, "fsm"):
                    self.fsm.transition_to(STATE_TYPING)
                self._clear_reference_snap()
                context.area.tag_redraw()
                return {'RUNNING_MODAL'}

            if event.type == "MOUSEMOVE":
                self.ctrl_copy_mode = bool(getattr(self, "ctrl_copy_toggled", False) or getattr(event, "ctrl", False))
                self.current_distance = self._mouse_distance_along_normal(context, event)

                self._update_through_snap()

                # 参考面吸附优先级低于数字输入，但高于普通距离。
                self._find_reference_face_snap(context, event)
                # 特殊点吸附使用和移动工具一致的颜色/标签，并将特殊点
                # 投影到当前推拉法线，作为更精确的 SU inference 距离。
                self._find_special_point_snap(context, event)
                self._maybe_log_drag_distance(context)

                context.area.tag_redraw()

        return {'RUNNING_MODAL'}


    def _store_last_pushpull_delta(self, context, distance, normal_world):
        """Persist the last Push/Pull as both signed scalar and world vector.

        SketchUp double-click repeats the previous Push/Pull amount.  Storing
        only a signed scalar is fragile when Blender recalculates or flips a
        face normal after a topology operation.  The world vector lets repeat
        infer the same physical direction, then project it onto the newly hit
        face normal.
        """
        try:
            d = float(distance)
            context.window_manager[LAST_DISTANCE_KEY] = d
        except Exception:
            d = 0.0
        try:
            n = self._safe_normal(normal_world)
            delta = n * d
            context.window_manager[LAST_DISTANCE_VECTOR_KEY] = [float(delta.x), float(delta.y), float(delta.z)]
        except Exception:
            pass

    def _resolve_repeat_distance(self, context, normal_world):
        """Return the distance to use for double-click repeat on current face."""
        try:
            last = float(context.window_manager.get(LAST_DISTANCE_KEY, 0.0))
        except Exception:
            last = 0.0

        n = self._safe_normal(normal_world)
        try:
            raw = context.window_manager.get(LAST_DISTANCE_VECTOR_KEY, None)
            if raw is not None and len(raw) >= 3:
                delta = Vector((float(raw[0]), float(raw[1]), float(raw[2])))
                projected = delta.dot(n)
                if abs(projected) >= MIN_DISTANCE:
                    return projected
        except Exception:
            pass

        return last

    def _repeat_last_push_pull(self, context, event):
        """SketchUp-style double-click: repeat the last Push/Pull distance."""
        self._update_hover(context, event)
        if not self.hit_obj or self.hit_face_index < 0:
            return False
        # First capture the current hit normal, then resolve the repeat value
        # against it.  This keeps repeated Z-up pushes going upward even if a
        # mesh rebuild flips the cap normal internally.
        hit_repeat_normal = self._snap_normal_to_axis(self.hit_normal_world)
        last = self._resolve_repeat_distance(context, hit_repeat_normal)
        if abs(last) < MIN_DISTANCE:
            return False

        self.start_obj = self.hit_obj
        self.start_face_index = self.hit_face_index
        self.start_location = self.hit_location
        self.start_normal_world = hit_repeat_normal
        self.start_face_world = self.hit_face_world[:]
        self.start_face_center = self._face_center_world(self.start_obj, self.start_face_index) or self.start_location
        self.through_distance = None
        self._sticky_through_snap = False
        self._calc_through_distance(context)
        self.reference_distance = None
        self.current_distance = last
        self.final_distance = last

        ok, intent = execute_pushpull_operation(
            context,
            self.start_obj,
            self.start_face_index,
            last,
            self.start_normal_world,
            through_distance=self.through_distance,
            sticky_through=False,
            ctrl_copy=bool(getattr(self, "ctrl_copy_toggled", False)),
        )
        if ok:
            self._store_last_pushpull_delta(context, last, self.start_normal_world)
            print(f"[SU PushPull] double-click repeat distance={last:.6f} mode={intent.mode}")
        self._log(context, "double_click_repeat", {
            "ok": bool(ok),
            "distance": last,
            "intent_mode": getattr(intent, "mode", None),
            "planned_backend": getattr(intent, "planned_backend", None),
            "used_backend": getattr(intent, "used_backend", None),
            "can_translate_shell_along_normal": getattr(intent, "can_translate_shell_along_normal", None),
            "has_complex_adjacent_topology": getattr(intent, "has_complex_adjacent_topology", None),
            "face_normal_points_inward": getattr(intent, "face_normal_points_inward", None),
            "mirrored_split_outward": getattr(intent, "mirrored_split_outward", None),
            "execution_distance": getattr(intent, "execution_distance", None),
            "execution_normal_world": getattr(intent, "execution_normal_world", None),
            "reason": getattr(intent, "plan_reason", None),
        })
        return ok

    def on_confirm(self, context, event):
        event_value = getattr(event, "value", "")

        if event_value == "DOUBLE_CLICK":
            # Blender can deliver the first press of a double-click before the
            # DOUBLE_CLICK value.  If that happened, clicks may already be 1 but
            # no real drag distance exists.  Treat that as SU repeat instead of
            # committing a zero-distance Push/Pull.
            if self.clicks == 0:
                self._repeat_last_push_pull(context, event)
                self.reset_tool(context)
                context.area.tag_redraw()
                return False
            if self.clicks == 1:
                try:
                    pending = self._get_final_distance()
                except Exception:
                    pending = 0.0
                if pending is None or abs(pending) < MIN_DISTANCE:
                    self._repeat_last_push_pull(context, event)
                    self.reset_tool(context)
                    context.area.tag_redraw()
                    return False

        if self.clicks == 0:
            self._begin_push_pull(context, event)
            context.area.tag_redraw()
            return False

        if self.clicks == 1:
            self.execute_push_pull(context)
            self.reset_tool(context)
            context.area.tag_redraw()
            return False

        return False

    # ------------------------------------------------------------------
    # Execute
    # ------------------------------------------------------------------

    def _should_use_legacy_through_hole(self, final_dist):
        """
        判断是否进入 V12 贯穿开洞路径。

        CSG / Boolean 底层适合普通外拉、内推和连续推拉，
        但在“子面反向推到背面并开洞”的场景里，布尔差集容易在背面共面处保留盖面。
        用户提供的 V14 + mesh_ops V12 版本在该场景功能最完整，
        因此只把“明确贯穿 / 接近贯穿”的操作交给 legacy 开洞逻辑，
        其他普通推拉继续走 CSG 安全底层，避免回退旧侧墙识别的大范围风险。
        """
        if final_dist >= -MIN_DISTANCE:
            return False

        if self.through_distance is None:
            return False

        target = self.through_distance
        if target is None or target >= -MIN_DISTANCE:
            return False

        # 鼠标吸附到贯穿位置时，直接使用 legacy 开洞。
        if self._sticky_through_snap:
            return True

        # 数字输入或参考吸附刚好接近背面深度时，也应视为开洞意图。
        tolerance = max(0.002, abs(target) * 0.035)
        return abs(final_dist - target) <= tolerance

    def execute_push_pull(self, context):
        final_dist = self._get_final_distance()

        if not self.start_obj or self.start_face_index < 0:
            return False

        if final_dist is None or abs(final_dist) < MIN_DISTANCE:
            return False

        if hasattr(self, "fsm"):
            self.fsm.transition_to(STATE_CONFIRMING)


        ok, intent = execute_pushpull_operation(
            context,
            self.start_obj,
            self.start_face_index,
            final_dist,
            self.start_normal_world,
            through_distance=self.through_distance,
            sticky_through=self._sticky_through_snap,
            has_reference_snap=self.reference_distance is not None,
            reference_distance=self.reference_distance,
            ctrl_copy=bool(self.ctrl_copy_mode),
        )

        self._log(context, "execute", {
            "ok": bool(ok),
            "distance": final_dist,
            "intent_mode": getattr(intent, "mode", None),
            "intent_reason": getattr(intent, "reason", None),
            "topology_kind": getattr(intent, "topology_kind", None),
            "planned_backend": getattr(intent, "planned_backend", None),
            "used_backend": getattr(intent, "used_backend", None),
            "can_translate_shell_along_normal": getattr(intent, "can_translate_shell_along_normal", None),
            "has_complex_adjacent_topology": getattr(intent, "has_complex_adjacent_topology", None),
            "face_normal_points_inward": getattr(intent, "face_normal_points_inward", None),
            "mirrored_split_outward": getattr(intent, "mirrored_split_outward", None),
            "execution_distance": getattr(intent, "execution_distance", None),
            "execution_normal_world": getattr(intent, "execution_normal_world", None),
            "plan_reason": getattr(intent, "plan_reason", None),
            "ctrl_copy_mode": bool(self.ctrl_copy_mode),
        })

        if ok:
            self._store_last_pushpull_delta(context, final_dist, self.start_normal_world)
            print(f"[SU PushPull] mode={intent.mode} distance={intent.distance:.6f} ctrl={self.ctrl_copy_mode} reason={intent.reason}")

        return ok

    def on_cancel(self, context, event):
        self._log(context, "cancel", {"event": self._event_payload(event)})

    def on_cleanup(self, context):
        self._log(context, "cleanup")
        try:
            context.window.cursor_modal_restore()
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Draw
    # ------------------------------------------------------------------

    def _preview_face_points(self):
        if not self.start_face_world:
            return []
        d = self._get_final_distance()
        n = self.start_normal_world.normalized()
        return [p + n * d for p in self.start_face_world]

    def draw_overlay_3d(self, context):
        if not hasattr(self, "renderer"):
            return

        if self.current_snap:
            self._draw_cross(self.current_snap.world, size=0.11, color=self._snap_color(self.current_snap), width=5.0)

        if self.clicks == 0:
            if self.hit_face_world:
                pts = self.hit_face_world + [self.hit_face_world[0]]
                self.renderer.draw_2d_lines(
                    pts,
                    color=(1.0, 0.85, 0.1, 1.0),
                    line_width=3.0
                )

        elif self.clicks == 1:
            # 原面
            if self.start_face_world:
                self.renderer.draw_2d_lines(
                    self.start_face_world + [self.start_face_world[0]],
                    color=(1.0, 0.85, 0.1, 0.6),
                    line_width=2.0
                )

            # 预览面
            moved = self._preview_face_points()
            if moved:
                color = (1.0, 0.0, 1.0, 1.0) if self.reference_distance is not None else (1.0, 0.85, 0.1, 1.0)
                if self._sticky_through_snap and self.reference_distance is None:
                    color = (0.1, 1.0, 1.0, 1.0)

                self.renderer.draw_2d_lines(
                    moved + [moved[0]],
                    color=color,
                    line_width=4.0
                )

                # 侧向连接线
                for a, b in zip(self.start_face_world, moved):
                    self.renderer.draw_2d_lines(
                        [a, b],
                        color=(1.0, 0.85, 0.1, 0.4),
                        line_width=1.5
                    )

            # Ctrl copy mode hint is reflected in HUD text; geometry preview remains identical.

            # 参考面高亮
            if self.reference_face_world:
                self.renderer.draw_2d_lines(
                    self.reference_face_world + [self.reference_face_world[0]],
                    color=(1.0, 0.0, 1.0, 1.0),
                    line_width=4.0
                )

            # 参考点十字
            if self.reference_point is not None:
                ref_color = self._snap_color(self.current_snap) if self.current_snap else (1.0, 0.85, 0.1, 1.0)
                self._draw_cross(self.reference_point, size=0.12, color=ref_color, width=4.0)

    def draw_overlay_2d(self, context):
        if not hasattr(self, "renderer"):
            return

        if self.clicks == 0:
            text = "推拉工具 | 点击面开始"
            if bool(getattr(self, "ctrl_copy_toggled", False)):
                text += " | + Ctrl复制/分段"
        else:
            final = self._get_final_distance()
            if format_length_value is not None:
                text = f"推拉: {format_length_value(final, context, precision=0)}"
            else:
                text = f"推拉: {final * 1000.0:.0f}mm"

            if self.num_input.is_active and self.num_input.buffer:
                text += f" | 输入: {self.num_input.buffer}"
            elif self.reference_distance is not None:
                text += f" | {self.reference_label}"
            elif self._sticky_through_snap and self.through_distance is not None:
                text += " | 贯穿吸附"

            if bool(getattr(self, "ctrl_copy_toggled", False)):
                text += " | + Ctrl复制/分段"

            text += " | 靠近其他面可对齐"

        draw_hud(self.renderer, text)
        if self.current_snap:
            try:
                snap_color = self._snap_color(self.current_snap)
                self.renderer.draw_text(
                    self.current_snap.display_label(),
                    x=max(8, int(getattr(self, "mouse_x", 40)) + 18),
                    y=max(8, int(getattr(self, "mouse_y", 80)) + 18),
                    font_size=18,
                    color=snap_color,
                )
            except Exception:
                pass
        if bool(getattr(self, "ctrl_copy_toggled", False)):
            try:
                self.renderer.draw_text(
                    "+",
                    x=max(8, int(getattr(self, "mouse_x", 40)) + 18),
                    y=max(8, int(getattr(self, "mouse_y", 80)) - 18),
                    font_size=34,
                    color=(0.0, 1.0, 1.0, 1.0),
                )
            except Exception:
                pass


def register():
    bpy.utils.register_class(SUPushPullTool)


def unregister():
    bpy.utils.unregister_class(SUPushPullTool)
