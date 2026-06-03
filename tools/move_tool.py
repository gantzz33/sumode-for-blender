# su_modeling_mode/tools/move_tool.py
# -*- coding: utf-8 -*-
"""
SU Move Tool

新增：
- Ctrl 单击式切换复制模式，不是按住生效；
- 复制模式下原对象保留，显示 + 状态和目标包围盒预览；
- 支持输入距离精确移动/复制；
- 第一次复制完成后支持 *n / xn 继续复制 n 份；
- 支持 /n 在原对象和第一次副本之间等分，保留终点副本并插入中间副本；
- 普通移动预览阶段过滤被移动对象自身的吸附候选；复制模式允许源对象特殊点参与推理；
- 普通移动确认后自动退出工具，防止误移；复制移动确认后只保留 *n / /n 阵列等待，不再允许鼠标重新开始移动。
"""

import bpy
import time
from mathutils import Vector
from bpy_extras.view3d_utils import region_2d_to_origin_3d, region_2d_to_vector_3d, location_3d_to_region_2d

from .base_tool import SUBaseTool
from ..core.overlay_renderer import GhostRenderer
from ..core.snap_engine import make_default_snap_engine, SNAP_GUIDE_LINE, SNAP_GUIDE_POINT, SNAP_OBJECT_ORIGIN, snap_color_for_candidate
from ..core.numeric_input import NumericInput
from ..core.hud import draw_measurement_hud, HUD_DISTANCE_COLOR, HUD_HINT_COLOR
from ..core.array_copy import (
    duplicate_objects_with_delta,
    make_linear_copies,
    make_divide_copies,
    select_only,
)
try:
    from ..core import interaction_logger
except Exception:
    interaction_logger = None
try:
    from ..preferences import format_length_value
except Exception:
    def format_length_value(value_m, context=None, precision=0):
        return f"{value_m:.3f}m"
try:
    from ..core.text3d_ops import normalize_text3d_selection
except Exception:
    normalize_text3d_selection = None


CTRL_KEYS = {"LEFT_CTRL", "RIGHT_CTRL", "CTRL", "LEFTCTRL", "RIGHTCTRL"}
ARRAY_START_KEYS = {"NUMPAD_ASTERIX", "ASTERIX"}
DIVIDE_START_KEYS = {"NUMPAD_SLASH", "SLASH"}
ACTIVE_MOVE_TOOL = None
ADDON_KEYMAPS = []

DIGIT_KEYS = {
    'ZERO': '0', 'ONE': '1', 'TWO': '2', 'THREE': '3', 'FOUR': '4',
    'FIVE': '5', 'SIX': '6', 'SEVEN': '7', 'EIGHT': '8', 'NINE': '9',
    'NUMPAD_0': '0', 'NUMPAD_1': '1', 'NUMPAD_2': '2', 'NUMPAD_3': '3',
    'NUMPAD_4': '4', 'NUMPAD_5': '5', 'NUMPAD_6': '6', 'NUMPAD_7': '7',
    'NUMPAD_8': '8', 'NUMPAD_9': '9',
}


class SUMoveTool(SUBaseTool):
    bl_idname = "su_mode.move_tool"
    bl_label = "SU Move Tool"

    def on_invoke(self, context, event):
        global ACTIVE_MOVE_TOOL
        ACTIVE_MOVE_TOOL = self

        self.renderer = GhostRenderer()
        self.snap_engine = make_default_snap_engine(context, pixel_radius=32.0)
        self.num_input = NumericInput()

        self.objects = [obj for obj in context.selected_objects if obj]
        if normalize_text3d_selection is not None:
            try:
                self.objects = normalize_text3d_selection(self.objects)
            except Exception:
                pass
        if not self.objects:
            self.report({'WARNING'}, "请先选择要移动/复制的对象")
            return False

        self.stage = 0
        self.base = None
        self.target = None
        self.delta = Vector((0, 0, 0))
        self.original_mats = {obj.name: obj.matrix_world.copy() for obj in self.objects}
        self.current_snap = None
        self.axis_lock = None  # Explicit lock from arrow keys / X/Y/Z
        self.auto_axis_lock = None  # Temporary SU-style axis inference while dragging
        self.shift_down = False
        self.mouse_x = getattr(event, "mouse_region_x", 40)
        self.mouse_y = getattr(event, "mouse_region_y", 80)

        # SU Copy Move state. Ctrl is a toggle event, not a hold state.
        # Do not bind copy_mode to event.ctrl directly: in SketchUp, Ctrl is
        # pressed once to toggle Copy and pressed once again to return to Move.
        self.copy_mode = False
        self._ctrl_down_latched = bool(getattr(event, "ctrl", False))
        self._last_ctrl_event_was_press = False
        self.copy_preview_dirty = False
        self._last_toggle_time = 0.0
        self._toggle_debounce_seconds = 0.16
        self._last_logged_snap_key = None
        # When Copy mode is active, selected geometry also contributes moving
        # source anchors (vertices/midpoints/origins).  This lets the ghost copy
        # snap by its own special points instead of only by the initial base point.
        self.copy_source_anchor = None

        # Last confirmed copy state for *n/xn and /n.
        self.last_copy_delta = None
        self.last_copy_source_objects = []
        self.last_copy_original_mats = {}
        self.last_copy_objects = []

        self.array_mode = None  # "MULTIPLY" or "DIVIDE"
        self.array_buffer = ""

        # After a confirmed Copy Move, SketchUp allows immediate *n or /n input.
        # However, keeping the full Move tool alive lets a stray click start a
        # second move.  Use an array-only waiting state: no new base point can
        # be picked; the user may only type *n / /n, or click/Enter/Esc to exit.
        self.awaiting_array_only = False

        self._set_cursor_for_mode(context)
        self._update_status(context)
        self._log(context, "invoke", {"event": self._event_payload(event), "objects": [o.name for o in self.objects]})
        self._redraw(context)
        return True

    # ------------------------------------------------------------------
    # UI/status helpers
    # ------------------------------------------------------------------

    def _redraw(self, context):
        try:
            if context.area:
                context.area.tag_redraw()
            for area in context.screen.areas:
                if area.type == "VIEW_3D":
                    area.tag_redraw()
        except Exception:
            pass

    def _set_cursor_for_mode(self, context):
        # Blender does not expose a true SketchUp-style cursor-with-plus for
        # modal operators.  We still change the modal cursor where supported,
        # and draw a clear + next to the mouse in the 2D HUD.
        try:
            if self.copy_mode:
                for cursor in ("CROSSHAIR", "MOVE_X", "DEFAULT"):
                    try:
                        context.window.cursor_modal_set(cursor)
                        return
                    except Exception:
                        continue
            for cursor in ("MOVE_X", "DEFAULT"):
                try:
                    context.window.cursor_modal_set(cursor)
                    return
                except Exception:
                    continue
        except Exception:
            pass

    def _remember_mouse(self, event):
        try:
            self.mouse_x = int(getattr(event, "mouse_region_x", self.mouse_x))
            self.mouse_y = int(getattr(event, "mouse_region_y", self.mouse_y))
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

    def _state_payload(self):
        snap = getattr(self, "current_snap", None)
        return {
            "stage": getattr(self, "stage", None),
            "copy_mode": getattr(self, "copy_mode", None),
            "axis_lock": getattr(self, "axis_lock", None),
            "auto_axis_lock": getattr(self, "auto_axis_lock", None),
            "array_mode": getattr(self, "array_mode", None),
            "array_buffer": getattr(self, "array_buffer", None),
            "awaiting_array_only": getattr(self, "awaiting_array_only", None),
            "delta": list(getattr(self, "delta", Vector((0, 0, 0))).to_tuple()) if hasattr(getattr(self, "delta", None), "to_tuple") else None,
            "snap_type": getattr(snap, "type", None),
            "snap_label": snap.display_label() if snap else None,
            "snap_obj": getattr(snap, "obj_name", "") if snap else "",
            "copy_source_anchor": (getattr(self, "copy_source_anchor", None) or {}).get("label"),
        }

    def _log(self, context, action, data=None):
        if interaction_logger is None:
            return
        payload = {"state": self._state_payload()}
        if data:
            payload.update(data)
        try:
            interaction_logger.log(context, "move_tool", action, payload)
        except Exception:
            pass

    def _event_ctrl_down(self, event):
        # Blender may report modifier-only keys either as LEFT_CTRL/RIGHT_CTRL
        # events or as ctrl=True on the next mouse/keyboard event.  Support both.
        if event.type in CTRL_KEYS:
            return event.value != "RELEASE"
        return bool(getattr(event, "ctrl", False))

    def _toggle_copy_mode(self, context, source="modal", event=None, force=None):
        now = time.monotonic()
        # Prevent double toggles when both a keymap operator and the modal event
        # receive the same physical Ctrl press.
        if now - getattr(self, "_last_toggle_time", 0.0) < getattr(self, "_toggle_debounce_seconds", 0.16):
            self._log(context, "copy_toggle_ignored_debounce", {"source": source, "event": self._event_payload(event)})
            return False

        self.copy_mode = (not self.copy_mode) if force is None else bool(force)
        self._last_toggle_time = now
        self._set_cursor_for_mode(context)
        if self.stage == 1:
            self._preview_move(context, event=None, use_numeric=True)
        self._update_status(context)
        self._log(context, "copy_mode_toggled", {"source": source, "event": self._event_payload(event)})
        self._redraw(context)
        return True

    def external_toggle_copy_mode(self, context):
        return self._toggle_copy_mode(context, source="keymap_operator", event=None)

    def _consume_ctrl_toggle(self, context, event):
        """Toggle Copy mode on Ctrl press, with multiple Blender-event fallbacks."""
        ctrl_down = self._event_ctrl_down(event)

        # Log suspicious Ctrl-related events so field testing can show what
        # Blender actually delivered on this machine/version.
        if event.type in CTRL_KEYS or bool(getattr(event, "ctrl", False)):
            self._log(context, "ctrl_event_seen", {"event": self._event_payload(event), "latched": self._ctrl_down_latched})

        if ctrl_down and not self._ctrl_down_latched:
            self._ctrl_down_latched = True
            return self._toggle_copy_mode(context, source="modal_rising_edge", event=event)

        if not ctrl_down and self._ctrl_down_latched:
            self._ctrl_down_latched = False
            if event.type in CTRL_KEYS and event.value == "RELEASE":
                self._last_ctrl_event_was_press = False
            return False

        # Raw key fallback: some builds deliver LEFT_CTRL PRESS without event.ctrl
        # changing on that exact event.
        if event.type in CTRL_KEYS and event.value == "PRESS" and not self._last_ctrl_event_was_press:
            self._ctrl_down_latched = True
            self._last_ctrl_event_was_press = True
            return self._toggle_copy_mode(context, source="modal_raw_ctrl_press", event=event)

        return False

    def _update_status(self, context):
        mode = "复制移动" if self.copy_mode else "移动"
        if self.stage == 0:
            if getattr(self, "awaiting_array_only", False) and self.last_copy_delta is not None:
                context.workspace.status_text_set(
                    "复制移动完成：可输入 *n 或 /n 阵列；点击/Enter/ESC 退出 Move"
                )
            elif self.last_copy_delta is not None:
                context.workspace.status_text_set(
                    f"{mode}：可输入 *n/xn 或 /n 阵列；点击/Enter/ESC 退出"
                )
            else:
                context.workspace.status_text_set(f"{mode}：点击移动基点 | Ctrl切换复制")
        else:
            context.workspace.status_text_set(
                f"{mode}：点击目标点或输入距离 | 沿红/绿/蓝方向拖动自动推理 | 方向键锁轴(←绿 →红 ↑蓝) | Shift自由 | Ctrl切换复制"
            )

    # ------------------------------------------------------------------
    # Mouse/snap helpers
    # ------------------------------------------------------------------


    def _snap_key(self, snap):
        if not snap:
            return None
        try:
            world = tuple(round(v, 5) for v in snap.world)
        except Exception:
            world = None
        return (getattr(snap, "type", ""), getattr(snap, "obj_name", ""), getattr(snap, "element_index", -1), world)

    def _maybe_log_snap_change(self, context):
        key = self._snap_key(self.current_snap)
        if key != getattr(self, "_last_logged_snap_key", None):
            self._last_logged_snap_key = key
            if self.current_snap:
                self._log(context, "snap_changed", {
                    "snap_type": self.current_snap.type,
                    "snap_label": self.current_snap.display_label(),
                    "world": self.current_snap.world,
                    "screen_distance": getattr(self.current_snap, "screen_distance", None),
                    "obj_name": getattr(self.current_snap, "obj_name", ""),
                })
            else:
                self._log(context, "snap_cleared")

    def _moving_object_names(self):
        """Names that should not be target snap candidates while preview-moving.

        In SketchUp-style Move, after the user picks the base point the moving
        selection should follow the cursor, while the target snap should come
        from scene/reference geometry.  If we keep snapping to the selected
        objects themselves, the moving preview can hide/beat vertices and
        midpoints on the destination object, so the colored special-point
        feedback appears not to change.
        """
        return {getattr(obj, "name", "") for obj in getattr(self, "objects", []) if obj}

    def _moving_selection_has_guides(self):
        try:
            from ..core.guides import is_guide_object
            return any(is_guide_object(obj) for obj in getattr(self, "objects", []) or [])
        except Exception:
            return False

    def _find_snap(self, context, mouse_xy, exclude_moving=False):
        """Find nearest snap, with Move-specific guide and world-origin acquisition."""
        def merge_special_snaps(normal_snap, excluded_names=None):
            snap = normal_snap
            try:
                origin_snap = self._world_origin_snap(context, mouse_xy)
                snap = self._prefer_snap(snap, origin_snap)
                if origin_snap and snap is origin_snap:
                    self._log(context, "world_origin_snap_used", {
                        "origin_dist": getattr(origin_snap, "screen_distance", None),
                        "normal_label": normal_snap.display_label() if normal_snap else None,
                    })
            except Exception as e:
                self._log(context, "world_origin_snap_failed", {"error": str(e)})

            try:
                guide_snap = self._guide_snap_under_mouse(context, mouse_xy, exclude_names=excluded_names)
            except Exception as e:
                self._log(context, "guide_mouse_snap_failed", {"error": str(e)})
                guide_snap = None
            if not guide_snap:
                return snap
            if snap is None:
                self._log(context, "guide_mouse_snap_used", {
                    "reason": "no_normal_snap",
                    "guide_label": guide_snap.display_label(),
                    "guide_dist": getattr(guide_snap, "screen_distance", None),
                })
                return guide_snap

            n_type = getattr(snap, "type", "")
            n_dist = float(getattr(snap, "screen_distance", 999999.0))
            g_dist = float(getattr(guide_snap, "screen_distance", 999999.0))
            weak_types = {"EDGE_POINT", "FACE_CENTER", "BOUNDS_CENTER", "OBJECT_ORIGIN"}
            if g_dist + 10.0 < n_dist or g_dist <= 56.0 or (n_type in weak_types and g_dist <= max(96.0, n_dist + 36.0)) :
                self._log(context, "guide_mouse_snap_used", {
                    "reason": "stronger_than_normal",
                    "guide_label": guide_snap.display_label(),
                    "guide_dist": g_dist,
                    "normal_type": n_type,
                    "normal_label": snap.display_label() if snap else None,
                    "normal_dist": n_dist,
                })
                return guide_snap
            return snap

        if not exclude_moving:
            return merge_special_snaps(self.snap_engine.find_nearest(context, mouse_xy))

        excluded = self._moving_object_names()
        if not excluded:
            return merge_special_snaps(self.snap_engine.find_nearest(context, mouse_xy))

        try:
            candidates = self.snap_engine.collect_candidates(context, mouse_xy=mouse_xy)
            before = len(candidates)
            candidates = [c for c in candidates if getattr(c, "obj_name", "") not in excluded]
            snap = self.snap_engine.find_nearest(context, mouse_xy, candidates=candidates)
            snap = merge_special_snaps(snap, excluded_names=excluded)
            self._log(context, "snap_candidates_filtered", {
                "excluded_objects": sorted(excluded),
                "before": before,
                "after": len(candidates),
                "result_type": getattr(snap, "type", None),
                "result_label": snap.display_label() if snap else None,
                "result_obj": getattr(snap, "obj_name", "") if snap else "",
            })
            return snap
        except Exception as e:
            self._log(context, "snap_filter_failed", {"error": str(e)})
            return merge_special_snaps(self.snap_engine.find_nearest(context, mouse_xy), excluded_names=excluded)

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

    def _world_origin_snap(self, context, mouse_xy, radius_px=None):
        """Return a snap candidate for the global XYZ origin when near cursor."""
        try:
            world = Vector((0.0, 0.0, 0.0))
            screen = self._screen_pos(context, world)
            dist = self._screen_distance(screen, mouse_xy)
            if dist is None:
                return None
            if radius_px is None:
                radius_px = max(float(getattr(self.snap_engine, "pixel_radius", 32.0)) * 1.5, 42.0)
            if dist > float(radius_px):
                return None
            c = self.snap_engine._make_candidate(
                SNAP_OBJECT_ORIGIN,
                world,
                "",
                -9999,
                "世界原点",
            )
            c.screen_distance = dist
            c.screen_position = screen
            c.priority = 0
            return c
        except Exception:
            return None

    def _prefer_snap(self, current, candidate):
        """Pick the better snap candidate using distance and SU snap priority."""
        if candidate is None:
            return current
        if current is None:
            return candidate
        try:
            c_dist = float(getattr(current, "screen_distance", 999999.0))
            n_dist = float(getattr(candidate, "screen_distance", 999999.0))
            c_pri = int(getattr(current, "priority", 99))
            n_pri = int(getattr(candidate, "priority", 99))
            # Higher priority points can win even when a few pixels farther.
            c_score = c_dist + c_pri * 3.0
            n_score = n_dist + n_pri * 3.0
            return candidate if n_score <= c_score else current
        except Exception:
            return current

    def _ray_from_mouse_xy(self, context, mouse_xy):
        try:
            ro = region_2d_to_origin_3d(context.region, context.region_data, mouse_xy)
            rd = region_2d_to_vector_3d(context.region, context.region_data, mouse_xy).normalized()
            return ro, rd
        except Exception:
            return None, None

    def _closest_point_on_world_segment(self, point, start, end):
        """Closest world-space point on a guide segment to a world point."""
        try:
            p = Vector(point)
            a = Vector(start)
            b = Vector(end)
            ab = b - a
            denom = ab.length_squared
            if denom <= 1e-12:
                return a.copy(), 0.0
            t = (p - a).dot(ab) / denom
            t = max(0.0, min(1.0, float(t)))
            return a + ab * t, t
        except Exception:
            return None, 0.0

    def _closest_point_on_guide_from_mouse(self, context, start, end, mouse_xy):
        """Return a stable point on a guide for a mouse position.

        v1.5.2: use multiple acquisition strategies and choose the candidate
        that is actually closest in screen space.  This fixes close-up views
        where the old Z-plane method missed the reference line, while still
        avoiding the huge far-away jumps seen in earlier ray-only versions.
        """
        a = Vector(start)
        b = Vector(end)
        v = b - a
        if v.length_squared <= 1e-12:
            screen = self._screen_pos(context, a)
            return a.copy(), 0.0, self._screen_distance(screen, mouse_xy)

        candidates = []

        def add(world, t):
            try:
                t = max(0.0, min(1.0, float(t)))
                world = Vector(world)
                screen = self._screen_pos(context, world)
                dist = self._screen_distance(screen, mouse_xy)
                if dist is not None:
                    candidates.append((world, t, dist))
            except Exception:
                pass

        # 1) Pure screen-space line acquisition.  This is closest to what the
        # user expects visually and is especially important when zoomed in.
        try:
            s0 = self._screen_pos(context, a)
            s1 = self._screen_pos(context, b)
            if s0 is not None and s1 is not None:
                _, t, dist = self._closest_point_on_screen_segment(s0, s1, mouse_xy)
                if dist is not None:
                    add(a.lerp(b, t), t)
        except Exception:
            pass

        # 2) Project the mouse ray to the guide's Z plane, then to the guide.
        try:
            ro, rd = self._ray_from_mouse_xy(context, mouse_xy)
            if ro is not None and rd is not None and abs(float(rd.z)) > 1e-9:
                z = (a.z + b.z) * 0.5
                t_ray = (z - ro.z) / rd.z
                if t_ray >= 0.0:
                    plane_point = ro + rd * t_ray
                    t = (plane_point - a).dot(v) / v.length_squared
                    t = max(0.0, min(1.0, float(t)))
                    add(a + v * t, t)
        except Exception:
            pass

        # 3) Closest approach between mouse ray and guide line.
        try:
            ro, rd = self._ray_from_mouse_xy(context, mouse_xy)
            if ro is not None and rd is not None:
                u = rd.normalized()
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
            return None, 0.0, None
        candidates.sort(key=lambda item: item[2])
        world, t, dist = candidates[0]
        return world, t, dist

    def _collect_moving_source_anchors(self, prefix=None, limit=None):
        """Special points from the moving selection, in original world space.

        Used by Copy mode and by normal Move when snapping a whole collection /
        object to a guide line.  This lets the moving geometry's own vertices,
        edge midpoints and face centers participate in SU-style inference rather
        than only using the initially clicked base point.
        """
        if prefix is None:
            prefix = "复制源" if self.copy_mode else "移动源"
        anchors = []

        def append_anchor(anchor):
            if limit is not None and len(anchors) >= int(limit):
                return False
            anchors.append(anchor)
            return True
        for obj in getattr(self, "objects", []) or []:
            old = self.original_mats.get(getattr(obj, "name", ""))
            if old is None:
                continue
            try:
                append_anchor({
                    "type": "OBJECT_ORIGIN",
                    "world": old.translation.copy(),
                    "obj_name": obj.name,
                    "label": f"{prefix}原点 | {obj.name}",
                })
            except Exception:
                pass
            try:
                pts = [old @ Vector(corner) for corner in obj.bound_box]
                if pts:
                    min_v = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
                    max_v = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
                    append_anchor({
                        "type": "BOUNDS_CENTER",
                        "world": (min_v + max_v) * 0.5,
                        "obj_name": obj.name,
                        "label": f"{prefix}包围盒中心 | {obj.name}",
                    })
            except Exception:
                pass

            # Reference lines are lightweight Curve guide objects.  When the
            # selected object is a guide, its own endpoints/midpoint and the
            # picked base point should act as moving source anchors so the guide
            # can be placed precisely onto model vertices/midpoints/face centers.
            try:
                from ..core.guides import (
                    is_guide_object, GUIDE_START_PROP, GUIDE_END_PROP
                )
                if is_guide_object(obj):
                    start_local = obj.get(GUIDE_START_PROP)
                    end_local = obj.get(GUIDE_END_PROP)
                    if start_local is not None and end_local is not None:
                        a = old @ Vector(start_local)
                        b = old @ Vector(end_local)
                        append_anchor({
                            "type": "GUIDE_POINT",
                            "world": a,
                            "obj_name": obj.name,
                            "element_index": 0,
                            "label": f"{prefix}参考线端点 | {obj.name}",
                        })
                        append_anchor({
                            "type": "GUIDE_POINT",
                            "world": b,
                            "obj_name": obj.name,
                            "element_index": 1,
                            "label": f"{prefix}参考线端点 | {obj.name}",
                        })
                        append_anchor({
                            "type": "GUIDE_LINE",
                            "world": (a + b) * 0.5,
                            "obj_name": obj.name,
                            "element_index": -1,
                            "label": f"{prefix}参考线中点 | {obj.name}",
                        })
                        if getattr(self, "base", None) is not None:
                            append_anchor({
                                "type": "GUIDE_LINE",
                                "world": self.base.copy(),
                                "obj_name": obj.name,
                                "element_index": -2,
                                "label": f"{prefix}参考线取点 | {obj.name}",
                            })
            except Exception:
                pass

            if getattr(obj, "type", None) != 'MESH':
                continue
            data = getattr(obj, "data", None)
            if data is None:
                continue
            try:
                for i, v in enumerate(list(data.vertices)[:10000]):
                    if not append_anchor({
                        "type": "VERTEX",
                        "world": old @ v.co,
                        "obj_name": obj.name,
                        "element_index": i,
                        "label": f"{prefix}顶点 | {obj.name}",
                    }):
                        break
            except Exception:
                pass
            try:
                for i, e in enumerate(list(data.edges)[:5000]):
                    v0 = data.vertices[e.vertices[0]].co
                    v1 = data.vertices[e.vertices[1]].co
                    if not append_anchor({
                        "type": "EDGE_MID",
                        "world": old @ ((v0 + v1) * 0.5),
                        "obj_name": obj.name,
                        "element_index": i,
                        "label": f"{prefix}边中点 | {obj.name}",
                    }):
                        break
            except Exception:
                pass
            try:
                for i, poly in enumerate(list(data.polygons)[:2000]):
                    if not append_anchor({
                        "type": "FACE_CENTER",
                        "world": old @ poly.center,
                        "obj_name": obj.name,
                        "element_index": i,
                        "label": f"{prefix}面中心 | {obj.name}",
                    }):
                        break
            except Exception:
                pass
        return anchors

    def _nearest_copy_source_anchor(self, context, mouse_xy, provisional_delta, radius_px=None):
        """Find a moving/ghost source special point near the cursor."""
        best = None
        best_dist = float(radius_px if radius_px is not None else getattr(self.snap_engine, "pixel_radius", 32.0))
        try:
            prefix = "复制源" if self.copy_mode else "移动源"
            anchors = self._collect_moving_source_anchors(prefix=prefix)
        except Exception:
            anchors = []
        for anchor in anchors:
            try:
                preview_world = anchor["world"] + provisional_delta
                screen = self._screen_pos(context, preview_world)
                dist = self._screen_distance(screen, mouse_xy)
                if dist is None or dist > best_dist:
                    continue
                # Prefer real vertices/midpoints over object centers when close.
                priority = {"VERTEX": 0, "GUIDE_POINT": 0, "EDGE_MID": 1, "GUIDE_LINE": 1, "FACE_CENTER": 2, "BOUNDS_CENTER": 3, "OBJECT_ORIGIN": 4}.get(anchor.get("type"), 9)
                score = dist + priority * 2.0
                if best is None or score < best["score"]:
                    best = dict(anchor)
                    best["preview_world"] = preview_world
                    best["screen_distance"] = dist
                    best["score"] = score
            except Exception:
                continue
        return best

    def _closest_point_on_screen_segment(self, s0, s1, mouse_xy):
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
            class _P:
                pass
            p = _P()
            p.x = ax + abx * t
            p.y = ay + aby * t
            dx = mx - p.x
            dy = my - p.y
            return p, t, (dx * dx + dy * dy) ** 0.5
        except Exception:
            return None, 0.0, None


    def _selected_guide_snap_under_mouse(self, context, mouse_xy, radius_px=None):
        """Acquire a point on the selected guide itself for the Move base point.

        When the user selects a guide and activates Move, the first click should
        be allowed to land on that guide, even though stage-1 target snapping
        later excludes the moving guide from destination candidates.  Without
        this, the base point can fall on the construction plane instead of the
        visible guide, so moving a guide to a model vertex/midpoint feels
        inaccurate.
        """
        try:
            from ..core.guides import is_guide_object, guide_line_points
        except Exception:
            return None
        if radius_px is None:
            radius_px = max(float(getattr(self.snap_engine, "pixel_radius", 32.0)) * 5.0, 160.0)
        best = None
        best_score = float(radius_px)
        for guide_obj in getattr(self, "objects", []) or []:
            try:
                if not is_guide_object(guide_obj):
                    continue
                start, end = guide_line_points(guide_obj)
                if start is None or end is None:
                    continue
                s0 = self._screen_pos(context, start)
                s1 = self._screen_pos(context, end)
                if s0 is None or s1 is None:
                    continue

                for idx, pt in enumerate((start, end)):
                    ep_screen = self._screen_pos(context, pt)
                    dist = self._screen_distance(ep_screen, mouse_xy)
                    if dist is not None and dist <= best_score:
                        c = self.snap_engine._make_candidate(
                            SNAP_GUIDE_POINT,
                            pt,
                            getattr(guide_obj, "name", ""),
                            idx,
                            "参考线端点",
                        )
                        c.screen_distance = dist
                        c.screen_position = ep_screen
                        best = c
                        best_score = dist

                world, t, dist = self._closest_point_on_guide_from_mouse(context, start, end, mouse_xy)
                if world is None or dist is None or dist > best_score:
                    continue
                c = self.snap_engine._make_candidate(
                    SNAP_GUIDE_LINE,
                    world,
                    getattr(guide_obj, "name", ""),
                    -2,
                    "参考线取点",
                )
                c.screen_distance = dist
                c.screen_position = self._screen_pos(context, world)
                best = c
                best_score = dist
            except Exception:
                continue
        return best

    def _guide_snap_for_preview_point(self, context, preview_world, radius_px=None, exclude_names=None):
        """Return nearest guide snap for a moving source special point.

        This does not depend on the mouse being on the guide.  It projects the
        previewed vertex/midpoint/face-center to screen space and checks whether
        that point is visually close to any guide line.  That is the behavior
        users expect when moving an object/group onto a reference line.
        """
        try:
            from ..core.guides import iter_guide_objects, guide_line_points
        except Exception:
            return None
        try:
            screen = self._screen_pos(context, preview_world)
            if screen is None:
                return None
            mouse_xy = (float(screen.x), float(screen.y))
        except Exception:
            return None

        if radius_px is None:
            radius_px = max(float(getattr(self.snap_engine, "pixel_radius", 32.0)) * 4.5, 140.0)

        best = None
        best_score = float(radius_px)
        excluded = set(exclude_names or [])
        for guide_obj in iter_guide_objects(context) or []:
            try:
                if getattr(guide_obj, "name", "") in excluded:
                    continue
                start, end = guide_line_points(guide_obj)
                if start is None or end is None:
                    continue
                s0 = self._screen_pos(context, start)
                s1 = self._screen_pos(context, end)
                if s0 is None or s1 is None:
                    continue

                # Endpoints should win when the moving point is near them.
                for idx, pt in enumerate((start, end)):
                    ep_screen = self._screen_pos(context, pt)
                    dist = self._screen_distance(ep_screen, mouse_xy)
                    if dist is not None and dist <= best_score:
                        c = self.snap_engine._make_candidate(
                            SNAP_GUIDE_POINT,
                            pt,
                            getattr(guide_obj, "name", ""),
                            idx,
                            "参考线端点",
                        )
                        c.screen_distance = dist
                        c.screen_position = ep_screen
                        best = c
                        best_score = dist

                world, t = self._closest_point_on_world_segment(preview_world, start, end)
                if world is None:
                    continue
                screen = self._screen_pos(context, world)
                dist = self._screen_distance(screen, mouse_xy)
                if dist is None or dist > best_score:
                    continue
                c = self.snap_engine._make_candidate(
                    SNAP_GUIDE_LINE,
                    world,
                    getattr(guide_obj, "name", ""),
                    -1,
                    "参考线",
                )
                c.screen_distance = dist
                c.screen_position = screen
                best = c
                best_score = dist
            except Exception:
                continue
        return best

    def _guide_snap_under_mouse(self, context, mouse_xy, radius_px=None, exclude_names=None):
        """Find a guide snap using a wider, Move-tool-specific radius.

        The normal snap engine uses one global pixel radius for all targets.
        For SketchUp-like Move, reference lines should be easier to acquire,
        especially because the visible guide is drawn by overlay rather than as
        real geometry.  This helper only returns SU guide endpoints / guide-line
        closest points and is used as a fallback/override in _find_snap().
        """
        try:
            from ..core.guides import iter_guide_objects, guide_line_points
        except Exception:
            return None
        if radius_px is None:
            radius_px = max(float(getattr(self.snap_engine, "pixel_radius", 32.0)) * 7.0, 220.0)

        best = None
        best_score = float(radius_px)
        excluded = set(exclude_names or [])
        for guide_obj in iter_guide_objects(context) or []:
            try:
                if getattr(guide_obj, "name", "") in excluded:
                    continue
                start, end = guide_line_points(guide_obj)
                if start is None or end is None:
                    continue
                s0 = self._screen_pos(context, start)
                s1 = self._screen_pos(context, end)
                if s0 is None or s1 is None:
                    continue

                # Endpoints remain precise snap points and should beat the
                # generic closest-point-on-guide when equally near.
                for idx, pt in enumerate((start, end)):
                    ep_screen = self._screen_pos(context, pt)
                    dist = self._screen_distance(ep_screen, mouse_xy)
                    if dist is None or dist > best_score:
                        continue
                    c = self.snap_engine._make_candidate(
                        SNAP_GUIDE_POINT,
                        pt,
                        getattr(guide_obj, "name", ""),
                        idx,
                        "参考线端点",
                    )
                    c.screen_distance = dist
                    c.screen_position = ep_screen
                    c.priority = 0
                    best = c
                    best_score = dist

                world, t, dist = self._closest_point_on_guide_from_mouse(context, start, end, mouse_xy)
                if world is None or dist is None or dist > best_score:
                    continue
                c = self.snap_engine._make_candidate(
                    SNAP_GUIDE_LINE,
                    world,
                    getattr(guide_obj, "name", ""),
                    -1,
                    "参考线",
                )
                c.screen_distance = dist
                c.screen_position = self._screen_pos(context, world)
                c.priority = 1
                best = c
                best_score = dist
            except Exception:
                continue
        return best

    def _nearest_source_anchor_to_target_snap(self, context, target_snap, provisional_delta, radius_px=None, allowed_types=None):
        """Pair a moving-source anchor directly with the current target snap.

        Earlier versions tried to infer the source point from the mouse position.
        That is fragile for guides: the mouse may be on the target line while the
        moving geometry's vertex/midpoint is offset from the cursor.  This method
        instead compares every moved source anchor to the target snap in screen
        space and picks the nearest valid pair.
        """
        if target_snap is None:
            return None
        try:
            prefix = "复制源" if self.copy_mode else "移动源"
            anchors = self._collect_moving_source_anchors(prefix=prefix, limit=8000)
        except Exception:
            anchors = []
        if not anchors:
            return None

        if radius_px is None:
            radius_px = max(float(getattr(self.snap_engine, "pixel_radius", 32.0)) * 7.0, 220.0)

        try:
            target_screen = getattr(target_snap, "screen_position", None) or self._screen_pos(context, target_snap.world)
        except Exception:
            target_screen = None
        if target_screen is None:
            return None

        allowed = set(allowed_types) if allowed_types else None
        best = None
        best_score = float(radius_px)
        for anchor in anchors:
            try:
                if allowed is not None and anchor.get("type") not in allowed:
                    continue
                preview_world = anchor["world"] + provisional_delta
                screen = self._screen_pos(context, preview_world)
                dist = self._screen_distance(screen, (target_screen.x, target_screen.y))
                if dist is None or dist > best_score:
                    continue
                priority = {
                    "VERTEX": 0,
                    "GUIDE_POINT": 0,
                    "EDGE_MID": 1,
                    "GUIDE_LINE": 1,
                    "FACE_CENTER": 2,
                    "BOUNDS_CENTER": 3,
                    "OBJECT_ORIGIN": 4,
                }.get(anchor.get("type"), 9)
                score = dist + priority * 1.5
                if score < best_score:
                    best = dict(anchor)
                    best["preview_world"] = preview_world
                    best["screen_distance"] = dist
                    best["score"] = score
                    best_score = score
            except Exception:
                continue
        return best

    def _nearest_source_anchor_to_guide(self, context, provisional_delta):
        """Find a selected-geometry special point that is near a guide line.

        v1.4.3: use a dedicated guide-inference path with a wider screen radius.
        The previous implementation reused snap_engine._guide_candidates(), whose
        normal mouse snap radius was too strict for moving a whole object/group.
        """
        try:
            prefix = "复制源" if self.copy_mode else "移动源"
            anchors = self._collect_moving_source_anchors(prefix=prefix, limit=6000)
        except Exception:
            anchors = []

        best = None
        best_snap = None
        guide_radius = max(float(getattr(self.snap_engine, "pixel_radius", 32.0)) * 4.5, 140.0)
        best_score = guide_radius
        for anchor in anchors:
            try:
                preview_world = anchor["world"] + provisional_delta
                snap = self._guide_snap_for_preview_point(context, preview_world, radius_px=guide_radius)
                if not snap:
                    continue
                dist = float(getattr(snap, "screen_distance", 999999.0))
                priority = {"VERTEX": 0, "GUIDE_POINT": 0, "EDGE_MID": 1, "GUIDE_LINE": 1, "FACE_CENTER": 2, "BOUNDS_CENTER": 3, "OBJECT_ORIGIN": 4}.get(anchor.get("type"), 9)
                score = dist + priority * 1.5
                if score < best_score:
                    best = dict(anchor)
                    best["preview_world"] = preview_world
                    best["screen_distance"] = dist
                    best["score"] = score
                    best_snap = snap
                    best_score = score
            except Exception:
                continue
        return best, best_snap


    def _selection_extent_for_axis_drag(self, context):
        """Return a stable world length used to project locked-axis dragging.

        A fixed 1-unit axis handle becomes too small when the view is zoomed out,
        while projecting onto the construction plane breaks completely for Z-axis
        movement.  Use the moving selection size plus a fraction of view distance
        so the screen-space axis direction stays measurable and the drag remains
        smooth at different zoom levels.
        """
        extent = 1.0
        try:
            pts = []
            for obj in getattr(self, "objects", []) or []:
                old = self.original_mats.get(getattr(obj, "name", ""))
                if old is None:
                    continue
                pts.extend([old @ Vector(corner) for corner in obj.bound_box])
            if pts:
                min_v = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
                max_v = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
                extent = max(extent, (max_v - min_v).length)
        except Exception:
            pass
        try:
            rv3d = context.region_data
            vd = float(getattr(rv3d, "view_distance", 0.0) or 0.0)
            if vd > 0.0:
                extent = max(extent, vd * 0.08)
        except Exception:
            pass
        return max(extent, 1.0)

    def _axis_screen_direction(self, context, axis_name):
        """Return the 2D screen direction of a world axis from the current base."""
        try:
            if self.base is None:
                return None
            axis = self._axis_vector(axis_name)
            if axis is None:
                return None
            ref_len = self._selection_extent_for_axis_drag(context)
            s0 = self._screen_pos(context, self.base)
            s1 = self._screen_pos(context, self.base + axis * ref_len)
            if s0 is None or s1 is None:
                return None
            dx = float(s1.x) - float(s0.x)
            dy = float(s1.y) - float(s0.y)
            length = (dx * dx + dy * dy) ** 0.5
            if length < 6.0:
                # Axis is almost facing the camera; avoid noisy inference.
                return None
            return (dx / length, dy / length)
        except Exception:
            return None

    def _update_auto_axis_inference(self, context, event):
        """Infer red/green/blue movement axes from mouse direction, SU-style.

        This is a temporary inference, not a hard lock.  Arrow keys still create
        explicit locks.  Shift disables inference for free movement.
        """
        old_axis = getattr(self, "auto_axis_lock", None)
        self.auto_axis_lock = None
        if self.axis_lock or self.shift_down or self.base is None or event is None:
            return None
        try:
            s0 = self._screen_pos(context, self.base)
            if s0 is None:
                return None
            mx = float(getattr(event, "mouse_region_x", self.mouse_x)) - float(s0.x)
            my = float(getattr(event, "mouse_region_y", self.mouse_y)) - float(s0.y)
            m_len = (mx * mx + my * my) ** 0.5
            if m_len < 18.0:
                return None
            md = (mx / m_len, my / m_len)
            scored = []
            for axis_name in ("X", "Y", "Z"):
                ad = self._axis_screen_direction(context, axis_name)
                if ad is None:
                    continue
                # Sign does not matter: moving along +X or -X is still X inference.
                cos_abs = abs(md[0] * ad[0] + md[1] * ad[1])
                scored.append((cos_abs, axis_name))
            if not scored:
                return None
            scored.sort(reverse=True)
            best_score, best_axis = scored[0]
            second_score = scored[1][0] if len(scored) > 1 else 0.0
            # About 14 degrees tolerance; require enough separation to avoid flicker
            # when cursor direction is between two axes.
            if best_score >= 0.970 and (best_score - second_score) >= 0.045:
                self.auto_axis_lock = best_axis
            if old_axis != self.auto_axis_lock:
                self._log(context, "auto_axis_inference_changed", {
                    "axis": self.auto_axis_lock,
                    "best_score": best_score,
                    "second_score": second_score,
                    "mouse_vector_px": [mx, my],
                })
            return self.auto_axis_lock
        except Exception as e:
            self._log(context, "auto_axis_inference_failed", {"error": str(e)})
            self.auto_axis_lock = None
            return None

    def _axis_locked_delta_from_mouse(self, context, event):
        """Compute a smooth delta along the locked axis from mouse movement.

        The old Move path intersected the mouse ray with the base Z plane and
        then projected that delta onto the locked axis.  That makes Z movement
        either zero or extremely jumpy because the construction-plane delta has
        no reliable Z component.  This function instead projects the mouse onto
        the screen-space image of the locked axis, matching the interaction used
        by SU-style axis inference.
        """
        axis = self._axis_vector()
        if axis is None or self.base is None:
            return Vector((0, 0, 0))
        axis = axis.normalized()
        mouse_xy = (float(getattr(event, "mouse_region_x", self.mouse_x)), float(getattr(event, "mouse_region_y", self.mouse_y)))

        # Primary path: screen-space projection along the visible axis line.
        try:
            ref_len = self._selection_extent_for_axis_drag(context)
            s0 = self._screen_pos(context, self.base)
            s1 = self._screen_pos(context, self.base + axis * ref_len)
            if s0 is not None and s1 is not None:
                ax = float(s1.x) - float(s0.x)
                ay = float(s1.y) - float(s0.y)
                denom = ax * ax + ay * ay
                if denom > 16.0:
                    mx = mouse_xy[0] - float(s0.x)
                    my = mouse_xy[1] - float(s0.y)
                    units = ((mx * ax + my * ay) / denom) * ref_len
                    return axis * units
        except Exception as e:
            self._log(context, "axis_lock_screen_delta_failed", {"error": str(e), "axis": self.axis_lock})

        # Fallback: closest approach between mouse ray and the locked axis line.
        try:
            ro, rd = self._ray_from_mouse(context, event)
            if ro is not None and rd is not None:
                rd = rd.normalized()
                b = axis.dot(rd)
                w0 = self.base - ro
                c = axis.dot(w0)
                d = rd.dot(w0)
                denom = b * b - 1.0
                if abs(denom) > 1e-8:
                    s_ray = (b * c - d) / denom
                    units = b * s_ray - c
                    # Avoid pathological perspective jumps when the ray is almost
                    # parallel to the axis.  The user can still enter exact values.
                    limit = self._selection_extent_for_axis_drag(context) * 50.0
                    units = max(-limit, min(limit, float(units)))
                    return axis * units
        except Exception as e:
            self._log(context, "axis_lock_ray_delta_failed", {"error": str(e), "axis": self.axis_lock})

        return Vector((0, 0, 0))

    def _raw_mouse_plane_point(self, context, event):
        ro, rd = self._ray_from_mouse(context, event)
        z = self.base.z if self.base else 0.0
        den = rd.z
        if abs(den) < 1e-9:
            return ro + rd * 10
        return ro + rd * ((z - ro.z) / den)

    def _maybe_adjust_copy_delta_by_source_anchor(self, context, event, provisional_delta):
        """Adjust move/copy delta using source geometry special points.

        Copy mode: source vertices/midpoints/face centers can snap to the target
        geometry under the mouse.

        Normal move: the selected object's/group's own special points can also
        snap to SU guide lines, which fixes the case where a whole collection is
        moved toward a reference line but the mouse/base point itself is not
        exactly on the guide.
        """
        self.copy_source_anchor = None
        if event is None:
            return provisional_delta

        mouse_xy = (event.mouse_region_x, event.mouse_region_y)
        raw_point = self._raw_mouse_plane_point(context, event)
        raw_delta = self._apply_axis_lock(raw_point - self.base)

        # Pair moving-source special points directly to the current target snap.
        # This is the key for SU-like guide behavior:
        # - moving a guide: guide endpoint/midpoint/picked point can snap to a model vertex/midpoint/face center;
        # - moving geometry: object vertex/midpoint/face center can snap to a guide line/endpoint;
        # - copy move: source special points can snap to the target snap under the cursor.
        current_type = getattr(self.current_snap, "type", "") if self.current_snap else ""
        guide_target = current_type in {"GUIDE_LINE", "GUIDE_POINT"}
        moving_guides = self._moving_selection_has_guides()
        direct_pair_allowed = self.current_snap is not None and (
            self.copy_mode
            or moving_guides
            or (guide_target and current_type == "GUIDE_POINT")
        )
        if direct_pair_allowed:
            source_radius = max(float(getattr(self.snap_engine, "pixel_radius", 32.0)) * 3.5, 112.0) if (guide_target or moving_guides) else None
            allowed_types = {"GUIDE_POINT", "GUIDE_LINE"} if moving_guides else None
            anchor = self._nearest_source_anchor_to_target_snap(
                context,
                self.current_snap,
                provisional_delta,
                radius_px=source_radius,
                allowed_types=allowed_types,
            )
            # Fallback for copy mode: preserve the old "source point near cursor"
            # behavior when the direct target pairing did not find a confident pair.
            if anchor is None and self.copy_mode:
                anchor = self._nearest_copy_source_anchor(context, mouse_xy, raw_delta, radius_px=source_radius)
            if anchor:
                try:
                    delta = self.current_snap.world - anchor["world"]
                    delta = self._apply_axis_lock(delta)
                    anchor["preview_world"] = anchor["world"] + delta
                    self.copy_source_anchor = anchor
                    self._log(context, "source_anchor_target_snap", {
                        "anchor_type": anchor.get("type"),
                        "anchor_label": anchor.get("label"),
                        "target_type": current_type,
                        "target_snap": self.current_snap.display_label() if self.current_snap else None,
                        "target_obj": getattr(self.current_snap, "obj_name", "") if self.current_snap else "",
                        "delta": delta,
                    })
                    return delta
                except Exception as e:
                    self._log(context, "source_anchor_target_snap_failed", {"error": str(e)})
                    self.copy_source_anchor = None

        # New guide inference: check whether any previewed source special point
        # is close to a guide line, independent of the mouse position.  This is
        # what makes moving a whole object/group/collection automatically stick
        # to reference lines.
        try:
            guide_anchor, guide_snap = (None, None) if moving_guides else self._nearest_source_anchor_to_guide(context, provisional_delta)
            if guide_anchor is not None and guide_snap is not None:
                delta = guide_snap.world - guide_anchor["world"]
                delta = self._apply_axis_lock(delta)
                guide_anchor["preview_world"] = guide_anchor["world"] + delta
                self.copy_source_anchor = guide_anchor
                self.current_snap = guide_snap
                self._log(context, "source_anchor_guide_snap", {
                    "anchor_type": guide_anchor.get("type"),
                    "anchor_label": guide_anchor.get("label"),
                    "target_snap": guide_snap.display_label() if guide_snap else None,
                    "delta": delta,
                })
                return delta
        except Exception as e:
            self._log(context, "source_anchor_guide_snap_failed", {"error": str(e)})

        return provisional_delta

    def _snap_color(self, snap):
        return snap_color_for_candidate(snap, default=(0.2, 1.0, 0.2, 1.0))

    def _ray_from_mouse(self, context, event):
        mouse = (event.mouse_region_x, event.mouse_region_y)
        ro = region_2d_to_origin_3d(context.region, context.region_data, mouse)
        rd = region_2d_to_vector_3d(context.region, context.region_data, mouse).normalized()
        return ro, rd

    def _mouse_point(self, context, event):
        mouse = (event.mouse_region_x, event.mouse_region_y)
        # During target selection, do not let the moving selection itself win
        # the snap search.  This makes destination-object vertices/midpoints
        # correctly surface and therefore receive their SU-style colors.
        # 普通移动时过滤被移动对象，避免自身吸附干扰目标对象；
        # 复制模式下原对象保持不动，源对象顶点/中点/面中心也应作为 SU 推理点，
        # 例如用立方体左顶点作基点、吸附右顶点得到一个“宽度”的复制距离。
        self.current_snap = None

        # Stage 0 is the base-point pick.  If the selection contains a guide,
        # the base must be allowed to snap to the selected guide itself.  Stage 1
        # will still exclude the moving guide as a destination target.
        if self.stage == 0 and self._moving_selection_has_guides():
            try:
                self.current_snap = self._selected_guide_snap_under_mouse(context, mouse)
                if self.current_snap is not None:
                    self._log(context, "selected_guide_base_snap", {
                        "snap_type": self.current_snap.type,
                        "snap_label": self.current_snap.display_label(),
                        "world": self.current_snap.world,
                        "screen_distance": getattr(self.current_snap, "screen_distance", None),
                        "obj_name": getattr(self.current_snap, "obj_name", ""),
                    })
            except Exception as e:
                self._log(context, "selected_guide_base_snap_failed", {"error": str(e)})

        if self.current_snap is None:
            self.current_snap = self._find_snap(context, mouse, exclude_moving=(self.stage == 1 and not self.copy_mode))

        self._maybe_log_snap_change(context)
        if self.current_snap:
            return self.current_snap.world.copy()

        ro, rd = self._ray_from_mouse(context, event)
        z = self.base.z if self.base else 0.0
        den = rd.z
        if abs(den) < 1e-9:
            return ro + rd * 10
        return ro + rd * ((z - ro.z) / den)

    def _effective_axis_lock(self):
        """Return explicit lock first, otherwise temporary SU-style inferred axis."""
        if self.shift_down:
            return None
        return self.axis_lock or getattr(self, "auto_axis_lock", None)

    def _axis_vector(self, axis_name=None):
        axis_name = axis_name or self._effective_axis_lock()
        if axis_name == "X":
            return Vector((1, 0, 0))
        if axis_name == "Y":
            return Vector((0, 1, 0))
        if axis_name == "Z":
            return Vector((0, 0, 1))
        return None

    def _axis_color(self, axis_name=None):
        axis_name = axis_name or self._effective_axis_lock()
        if axis_name == "X":
            return (1.0, 0.1, 0.1, 1.0)
        if axis_name == "Y":
            return (0.1, 0.9, 0.1, 1.0)
        if axis_name == "Z":
            return (0.15, 0.35, 1.0, 1.0)
        return (0.15, 1.0, 1.0, 1.0)

    def _axis_label(self, axis_name=None):
        axis_name = axis_name or self._effective_axis_lock()
        return {"X": "红轴 X", "Y": "绿轴 Y", "Z": "蓝轴 Z"}.get(axis_name, "")

    def _apply_axis_lock(self, delta):
        axis = self._axis_vector()
        if axis is None:
            return delta
        return axis * delta.dot(axis)

    def _apply_numeric_distance(self, context):
        if not self.num_input.is_active or not self.num_input.buffer:
            return
        length = self.num_input.parse_length(context)
        if length is None:
            return

        direction = self.delta.copy()
        if direction.length <= 1e-9:
            axis = self._axis_vector()
            direction = axis if axis is not None else Vector((1, 0, 0))
        else:
            direction.normalize()
        self.delta = direction * length
        self.target = self.base + self.delta if self.base else None

    def _restore_originals(self):
        for obj in self.objects:
            old = self.original_mats.get(obj.name)
            if old:
                obj.matrix_world = old.copy()

    def _preview_move(self, context, event=None, use_numeric=False):
        if self.stage != 1 or self.base is None:
            return

        if event is not None:
            # SU-style temporary axis inference: when the cursor moves along the
            # visible red/green/blue axis direction, constrain movement to that
            # axis without requiring an arrow-key lock.
            self._update_auto_axis_inference(context, event)
            p = self._mouse_point(context, event)
            effective_axis = self._effective_axis_lock()
            if effective_axis:
                # Axis-constrained dragging, especially Z, must not be derived
                # only from the construction-plane point. Use the same smooth
                # screen-space axis projection for explicit and inferred axes.
                snap_delta = self._apply_axis_lock(p - self.base)
                mouse_delta = self._axis_locked_delta_from_mouse(context, event)
                provisional_delta = snap_delta if snap_delta.length > 1e-8 else mouse_delta
            else:
                provisional_delta = self._apply_axis_lock(p - self.base)
            # For geometry -> guide snapping, do not use the arbitrary point on
            # the long guide under the mouse as the raw movement delta.  Use the
            # normal construction-plane delta first, then let the source-anchor
            # guide solver project the moving vertex/midpoint/face-center onto
            # the guide.  This prevents huge jumps such as y=-800 on long guides.
            try:
                current_type = getattr(self.current_snap, "type", "") if self.current_snap else ""
                if current_type == SNAP_GUIDE_LINE and not self._moving_selection_has_guides() and not (self.axis_lock and not self.shift_down):
                    raw_point = self._raw_mouse_plane_point(context, event)
                    provisional_delta = self._apply_axis_lock(raw_point - self.base)
            except Exception:
                pass
            self.delta = self._maybe_adjust_copy_delta_by_source_anchor(context, event, provisional_delta)
            self.target = self.base + self.delta

        if use_numeric:
            self._apply_numeric_distance(context)
            if (not self.copy_mode) or (self.num_input.is_active and self.num_input.buffer):
                self.copy_source_anchor = None

        if self.copy_mode:
            # In SU Copy mode, the original stays put during preview.  We draw a
            # ghost bounding-box copy instead of temporarily moving real objects.
            self._restore_originals()
            return

        for obj in self.objects:
            old = self.original_mats.get(obj.name)
            if old:
                m = old.copy()
                m.translation = old.translation + self.delta
                obj.matrix_world = m

    # ------------------------------------------------------------------
    # Commit/cancel
    # ------------------------------------------------------------------

    def _reset_pending_numeric(self):
        self.num_input = NumericInput()

    def _cancel_preview(self, context):
        self._restore_originals()
        self.stage = 0
        self.base = None
        self.target = None
        self.delta = Vector((0, 0, 0))
        self.axis_lock = None
        self.auto_axis_lock = None
        self.array_mode = None
        self.array_buffer = ""
        self.awaiting_array_only = False
        self.copy_source_anchor = None
        self._reset_pending_numeric()
        self._update_status(context)

    def _commit_move(self, context):
        self._apply_numeric_distance(context)
        self._log(context, "commit_begin", {"copy_mode": self.copy_mode, "delta": self.delta})
        if self.copy_mode:
            self._restore_originals()
            copies = duplicate_objects_with_delta(context, self.objects, self.original_mats, self.delta, name_suffix="Copy")
            if not copies:
                self.report({'WARNING'}, "复制移动失败")
                return False

            self.last_copy_delta = self.delta.copy()
            self.last_copy_source_objects = list(self.objects)
            self.last_copy_original_mats = {k: v.copy() for k, v in self.original_mats.items()}
            self.last_copy_objects = copies
            self.awaiting_array_only = True
            select_only(context, copies)
            try:
                bpy.ops.ed.undo_push(message="SU Move Copy")
            except Exception:
                pass
            self.report({'INFO'}, f"已复制 {len(copies)} 个对象，可继续输入 *n 或 /n")
            self._log(context, "commit_copy", {"created_count": len(copies), "delta": self.delta, "created": [o.name for o in copies]})
        else:
            try:
                bpy.ops.ed.undo_push(message="SU Move")
            except Exception:
                pass
            self.last_copy_delta = None
            self.last_copy_source_objects = []
            self.last_copy_original_mats = {}
            self.last_copy_objects = []
            self.awaiting_array_only = False
            self.original_mats = {obj.name: obj.matrix_world.copy() for obj in self.objects}
            self._log(context, "commit_move", {"object_count": len(self.objects), "delta": self.delta})

        self.stage = 0
        self.base = None
        self.target = None
        self.delta = Vector((0, 0, 0))
        self.axis_lock = None
        self.copy_source_anchor = None
        self.array_mode = None
        self.array_buffer = ""
        self._reset_pending_numeric()
        self._update_status(context)
        return True

    # ------------------------------------------------------------------
    # SketchUp array input after first copy
    # ------------------------------------------------------------------

    def _array_available(self):
        return bool(self.stage == 0 and self.last_copy_delta is not None and self.last_copy_source_objects)

    def _start_array_input(self, mode):
        self.array_mode = mode
        self.array_buffer = ""
        try:
            self._log(bpy.context, "array_input_started", {"mode": mode})
        except Exception:
            pass

    def _handle_array_event(self, context, event):
        if event.value != 'PRESS' or not self._array_available():
            return False

        if self.array_mode is None:
            if event.type in ARRAY_START_KEYS or event.type == "X":
                self._start_array_input("MULTIPLY")
                self._update_status(context)
                self._redraw(context)
                return True
            if event.type in DIVIDE_START_KEYS:
                self._start_array_input("DIVIDE")
                self._update_status(context)
                self._redraw(context)
                return True
            return False

        if event.type in DIGIT_KEYS:
            self.array_buffer += DIGIT_KEYS[event.type]
            self._redraw(context)
            return True

        if event.type == 'BACK_SPACE':
            self.array_buffer = self.array_buffer[:-1]
            self._redraw(context)
            return True

        if event.type in {'RET', 'NUMPAD_ENTER'}:
            if not self.array_buffer:
                return True
            try:
                count = int(self.array_buffer)
            except Exception:
                self.report({'WARNING'}, "阵列数量无效")
                self.array_mode = None
                self.array_buffer = ""
                return True

            if self.array_mode == "MULTIPLY":
                created = make_linear_copies(
                    context,
                    self.last_copy_source_objects,
                    self.last_copy_original_mats,
                    self.last_copy_delta,
                    count,
                    start_index=2,
                )
                self.report({'INFO'}, f"已继续复制 {len(created)} 个对象")
                self._log(context, "array_multiply_committed", {"count_input": count, "created_count": len(created)})
            else:
                created = make_divide_copies(
                    context,
                    self.last_copy_source_objects,
                    self.last_copy_original_mats,
                    self.last_copy_delta,
                    count,
                )
                self.report({'INFO'}, f"已等分插入 {len(created)} 个对象")
                self._log(context, "array_divide_committed", {"count_input": count, "created_count": len(created)})

            if created:
                try:
                    bpy.ops.ed.undo_push(message="SU Move Copy Array")
                except Exception:
                    pass
                select_only(context, created)

            self.array_mode = None
            self.array_buffer = ""
            self.awaiting_array_only = False
            self._update_status(context)
            self._redraw(context)
            return True

        if event.type in {'ESC', 'RIGHTMOUSE'}:
            self.array_mode = None
            self.array_buffer = ""
            self._redraw(context)
            return True

        return True

    # ------------------------------------------------------------------
    # Modal events
    # ------------------------------------------------------------------

    def on_modal(self, context, event):
        self.shift_down = bool(getattr(event, "shift", False))
        self._remember_mouse(event)
        if event.type != "MOUSEMOVE" or bool(getattr(event, "ctrl", False)):
            self._log(context, "modal_event", {"event": self._event_payload(event)})

        if self._consume_ctrl_toggle(context, event):
            return {'RUNNING_MODAL'}

        if self._handle_array_event(context, event):
            return {'RUNNING_MODAL'}

        if getattr(self, "awaiting_array_only", False) and self.stage == 0:
            # A confirmed Copy Move should not allow an accidental extra click to
            # start another Move.  Keep only *n / /n input alive; everything else
            # is ignored until click/Enter/Esc exits through on_confirm/on_cancel.
            return {'RUNNING_MODAL'}

        if event.value == "PRESS" and event.type in {"RIGHT_ARROW", "LEFT_ARROW", "UP_ARROW"} and self.stage == 1:
            axis_map = {"RIGHT_ARROW": "X", "LEFT_ARROW": "Y", "UP_ARROW": "Z"}
            axis = axis_map.get(event.type)
            self.axis_lock = None if self.axis_lock == axis else axis
            self.auto_axis_lock = None
            self._preview_move(context, event=None, use_numeric=True)
            self._update_status(context)
            self._redraw(context)
            self._log(context, "axis_lock_toggle", {"axis": self.axis_lock, "source": event.type})
            return {'RUNNING_MODAL'}

        if event.value == "PRESS" and event.type in {"X", "Y", "Z"} and self.stage == 1:
            self.axis_lock = None if self.axis_lock == event.type else event.type
            self.auto_axis_lock = None
            self._preview_move(context, event=None, use_numeric=True)
            self._update_status(context)
            self._redraw(context)
            self._log(context, "axis_lock_toggle", {"axis": self.axis_lock, "source": event.type})
            return {'RUNNING_MODAL'}

        if event.value == "PRESS" and event.type == "BACK_SPACE":
            if self.stage == 1 and self.num_input.is_active and self.num_input.buffer:
                self.num_input.handle_event(event)
                self._preview_move(context, event=None, use_numeric=True)
            else:
                self._cancel_preview(context)
            self._redraw(context)
            return {'RUNNING_MODAL'}

        if self.stage == 1 and self.num_input.handle_event(event):
            self._preview_move(context, event=None, use_numeric=True)
            self._redraw(context)
            return {'RUNNING_MODAL'}

        if event.type == "MOUSEMOVE":
            if self.stage == 0:
                self._mouse_point(context, event)
            else:
                self._preview_move(context, event)
            self._redraw(context)
            return {'RUNNING_MODAL'}

        return {'RUNNING_MODAL'}

    def on_confirm(self, context, event):
        self._remember_mouse(event)

        if self.array_mode is not None:
            # BaseTool routes Enter/LeftMouse through on_confirm before on_modal.
            # Enter commits array input; a mouse click exits/cancels the narrow
            # post-copy array waiting mode instead of starting another move.
            if event.type in {'RET', 'NUMPAD_ENTER'}:
                self._handle_array_event(context, event)
            else:
                self.array_mode = None
                self.array_buffer = ""
            self.awaiting_array_only = False
            self._log(context, "finish_after_array_mode", {"event": self._event_payload(event)})
            self._redraw(context)
            return True

        if self.stage == 0:
            if getattr(self, "awaiting_array_only", False):
                # Copy Move has already been confirmed.  Do not let a stray click
                # begin a second move; click/Enter simply exits the tool.
                self.awaiting_array_only = False
                self._log(context, "finish_from_array_wait", {"event": self._event_payload(event)})
                self._redraw(context)
                return True

            self.objects = [obj for obj in context.selected_objects if obj]
            if not self.objects:
                self.report({'WARNING'}, "请先选择要移动/复制的对象")
                return False
            self.original_mats = {obj.name: obj.matrix_world.copy() for obj in self.objects}
            self.base = self._mouse_point(context, event)
            self.target = self.base.copy()
            self.stage = 1
            self._reset_pending_numeric()
            self._log(context, "move_base_set", {"base": self.base, "event": self._event_payload(event)})
            self._update_status(context)
            self._redraw(context)
            return False

        self._preview_move(context, event, use_numeric=True)
        was_copy = bool(self.copy_mode)
        self._commit_move(context)
        self._redraw(context)
        if was_copy and self.last_copy_delta is not None:
            # Preserve SketchUp's immediate *n / /n follow-up, but do not allow
            # another mouse-based move.  The next click/Enter exits.
            return False
        # Normal Move exits immediately after the transform is committed.
        return True

    def on_cancel(self, context, event):
        self._log(context, "cancel", {"event": self._event_payload(event)})
        self._cancel_preview(context)

    def on_cleanup(self, context):
        global ACTIVE_MOVE_TOOL
        if ACTIVE_MOVE_TOOL is self:
            ACTIVE_MOVE_TOOL = None
        try:
            self._log(context, "cleanup")
        except Exception:
            pass
        try:
            context.window.cursor_modal_restore()
        except Exception:
            pass
        if getattr(self, "stage", 0) == 1:
            self._restore_originals()

    # ------------------------------------------------------------------
    # Overlay drawing
    # ------------------------------------------------------------------

    def _draw_cross(self, p, size=0.08, color=(0.2, 1.0, 0.2, 1.0), width=3.0):
        self.renderer.draw_2d_lines([p + Vector((-size, 0, 0)), p + Vector((size, 0, 0))], color=color, line_width=width)
        self.renderer.draw_2d_lines([p + Vector((0, -size, 0)), p + Vector((0, size, 0))], color=color, line_width=width)
        self.renderer.draw_2d_lines([p + Vector((0, 0, -size)), p + Vector((0, 0, size))], color=color, line_width=width)

    def _draw_preview_bounds(self):
        if not self.copy_mode or self.stage != 1 or self.delta.length <= 1e-9:
            return
        edges = [
            (0, 1), (1, 3), (3, 2), (2, 0),
            (4, 5), (5, 7), (7, 6), (6, 4),
            (0, 4), (1, 5), (2, 6), (3, 7),
        ]
        for obj in self.objects:
            old = self.original_mats.get(obj.name)
            if old is None:
                continue
            try:
                pts = [old @ Vector(corner) + self.delta for corner in obj.bound_box]
                for a, b in edges:
                    self.renderer.draw_2d_lines([pts[a], pts[b]], color=(0.0, 0.9, 1.0, 0.9), line_width=2.0)
            except Exception:
                pass

    def draw_overlay_3d(self, context):
        if not hasattr(self, "renderer"):
            return

        if self.base is not None:
            self._draw_cross(self.base, color=(1.0, 0.85, 0.1, 1.0))

        # Always mark the actual snap candidate itself.  When axis lock is active
        # the target point can be projected away from the candidate; drawing both
        # prevents the destination object's special point from appearing
        # unhighlighted.
        if self.current_snap:
            snap_color = self._snap_color(self.current_snap)
            self._draw_cross(self.current_snap.world, size=0.11, color=snap_color, width=5.0)

        if self.copy_source_anchor:
            try:
                source_color = self._snap_color(type("_SnapProxy", (), {"type": self.copy_source_anchor.get("type", "")})())
                self._draw_cross(self.copy_source_anchor["preview_world"], size=0.095, color=source_color, width=4.0)
            except Exception:
                pass

        if self.target is not None:
            target_color = self._snap_color(self.current_snap)
            self._draw_cross(self.target, color=target_color, width=4.0)
            move_line_color = self._axis_color() if self._effective_axis_lock() else (0.15, 1.0, 1.0, 1.0)
            self.renderer.draw_2d_lines([self.base, self.target], color=move_line_color, line_width=3.0)
            # Draw a longer inferred/locked axis guide through the base point so
            # users can immediately see the SU-style red/green/blue inference.
            effective_axis = self._effective_axis_lock()
            if effective_axis:
                try:
                    axis = self._axis_vector(effective_axis)
                    length = self._selection_extent_for_axis_drag(context) * 1.8
                    self.renderer.draw_2d_lines(
                        [self.base - axis * length, self.base + axis * length],
                        color=self._axis_color(effective_axis),
                        line_width=2.0,
                    )
                except Exception:
                    pass
            self._draw_preview_bounds()

    def draw_overlay_2d(self, context):
        if not hasattr(self, "renderer"):
            return

        text = "移动工具"
        if self.copy_mode:
            text += " + 复制模式"
        text += " | "
        if getattr(self, "awaiting_array_only", False) and self.stage == 0:
            text += "已完成复制，可输入 *n 或 /n；点击退出"
        else:
            text += "点击基点" if self.stage == 0 else "点击目标点 / 输入距离 / 方向键锁轴 / Ctrl切换复制"
        if self.axis_lock and not self.shift_down:
            text += f" | 锁轴 {self._axis_label(self.axis_lock)}"
        elif getattr(self, "auto_axis_lock", None) and not self.shift_down:
            text += f" | 轴向推理 {self._axis_label(self.auto_axis_lock)}"
        if self.shift_down:
            text += " | Shift自由"
        if self.num_input.is_active and self.num_input.buffer:
            text += f" | 距离 {self.num_input.buffer}"
        elif self.stage == 1:
            try:
                label = "复制距离" if self.copy_mode else "移动距离"
                text += f" | {label} {format_length_value(self.delta.length, context)}"
            except Exception:
                pass
        if self.current_snap:
            text += f" | {self.current_snap.display_label()}"
        if self.copy_source_anchor:
            try:
                text += f" | {self.copy_source_anchor.get('label', '复制源特殊点')}"
            except Exception:
                pass
        if self.last_copy_delta is not None and self.stage == 0:
            try:
                text += f" | 上次复制间距 {format_length_value(self.last_copy_delta.length, context)}"
            except Exception:
                pass
            if getattr(self, "awaiting_array_only", False):
                text += " | 仅等待阵列输入"
        if self.array_mode:
            prefix = "*" if self.array_mode == "MULTIPLY" else "/"
            text += f" | 阵列输入 {prefix}{self.array_buffer}"

        self.renderer.draw_text(text, x=40, y=40, font_size=22, color=(1.0, 1.0, 0.0, 1.0))
        if self.stage == 1:
            try:
                dist_label = "复制距离" if self.copy_mode else "移动距离"
                dist_value = format_length_value(self.delta.length, context)
                draw_measurement_hud(
                    self.renderer,
                    dist_label,
                    dist_value,
                    "Ctrl切换复制" if not self.copy_mode else "复制模式",
                    y=78,
                    value_color=HUD_DISTANCE_COLOR,
                )
            except Exception:
                pass
        if self.current_snap:
            snap_color = self._snap_color(self.current_snap)
            label = self.current_snap.display_label()
            self.renderer.draw_text(
                label,
                x=max(8, self.mouse_x + 18),
                y=max(8, self.mouse_y + 18),
                font_size=18,
                color=snap_color,
            )
        if self.copy_source_anchor:
            try:
                self.renderer.draw_text(
                    self.copy_source_anchor.get("label", "复制源特殊点"),
                    x=max(8, self.mouse_x + 18),
                    y=max(8, self.mouse_y + 40),
                    font_size=16,
                    color=(0.7, 1.0, 0.7, 1.0),
                )
            except Exception:
                pass
        if getattr(self, "auto_axis_lock", None) and not self.axis_lock and not self.shift_down:
            try:
                self.renderer.draw_text(
                    self._axis_label(self.auto_axis_lock),
                    x=max(8, self.mouse_x + 18),
                    y=max(8, self.mouse_y + (62 if self.copy_source_anchor else 40)),
                    font_size=16,
                    color=self._axis_color(self.auto_axis_lock),
                )
            except Exception:
                pass
        if self.copy_mode:
            # Two feedback channels: a stable HUD label and a mouse-adjacent +,
            # matching SketchUp's visible copy-mode cursor hint as closely as
            # Blender's Python API allows.
            self.renderer.draw_text("+ 复制模式", x=40, y=78, font_size=28, color=(0.0, 1.0, 1.0, 1.0))
            self.renderer.draw_text("+", x=max(8, self.mouse_x + 18), y=max(8, self.mouse_y - 16), font_size=34, color=(0.0, 1.0, 1.0, 1.0))


class SU_OT_move_toggle_copy_mode(bpy.types.Operator):
    bl_idname = "su_mode.move_toggle_copy_mode"
    bl_label = "SU Move Toggle Copy Mode"
    bl_description = "Move 工具专用：Ctrl 单击切换复制模式"
    bl_options = {'INTERNAL'}

    def execute(self, context):
        tool = ACTIVE_MOVE_TOOL
        try:
            su_enabled = bool(context.window_manager.get("su_modeling_mode_enabled", False))
            active_tool = context.window_manager.get("su_active_tool", "")
        except Exception:
            su_enabled = False
            active_tool = ""

        if not su_enabled or active_tool != "move" or tool is None:
            return {'PASS_THROUGH'}

        try:
            if not tool._is_active_instance(context):
                return {'PASS_THROUGH'}
            ok = tool.external_toggle_copy_mode(context)
            if interaction_logger is not None:
                interaction_logger.log(context, "move_toggle_operator", "execute", {"ok": ok})
            return {'FINISHED'}
        except Exception as e:
            try:
                if interaction_logger is not None:
                    interaction_logger.log(context, "move_toggle_operator", "error", {"error": str(e)})
            except Exception:
                pass
            return {'PASS_THROUGH'}


def _register_move_keymaps():
    # Dedicated fallback for modifier-only Ctrl presses.  Some Blender builds do
    # not forward pure Ctrl events reliably to modal operators, so this keymap
    # calls the active Move instance directly.
    try:
        wm = bpy.context.window_manager
        kc = wm.keyconfigs.addon
        if not kc:
            return
        km = kc.keymaps.new(name='3D View', space_type='VIEW_3D')
        for key in ('LEFT_CTRL', 'RIGHT_CTRL'):
            try:
                kmi = km.keymap_items.new(SU_OT_move_toggle_copy_mode.bl_idname, key, 'PRESS')
                ADDON_KEYMAPS.append((km, kmi))
            except Exception as e:
                print(f"[SU MoveTool] Ctrl keymap failed for {key}: {e}")
    except Exception as e:
        print(f"[SU MoveTool] register keymaps failed: {e}")


def _unregister_move_keymaps():
    try:
        for km, kmi in ADDON_KEYMAPS:
            try:
                km.keymap_items.remove(kmi)
            except Exception:
                pass
    finally:
        ADDON_KEYMAPS.clear()


def register():
    bpy.utils.register_class(SUMoveTool)
    bpy.utils.register_class(SU_OT_move_toggle_copy_mode)
    _register_move_keymaps()


def unregister():
    _unregister_move_keymaps()
    try:
        bpy.utils.unregister_class(SU_OT_move_toggle_copy_mode)
    except RuntimeError:
        pass
    bpy.utils.unregister_class(SUMoveTool)
