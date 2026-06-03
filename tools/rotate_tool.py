# su_modeling_mode/tools/rotate_tool.py
# -*- coding: utf-8 -*-
"""SU Rotate Tool

SketchUp-style Rotate interaction, based on SU observation logs/screenshots:
- Hovering a face shows a circular protractor aligned to that face normal.
- Protractor color follows axis inference: red X, green Y, blue Z, grey for
  arbitrary/non-XYZ planes.
- Click rotation center, click reference direction, click target direction.
- Ctrl toggles rotate-copy mode; after the first copied rotation, *n and /n are
  accepted for SketchUp-style radial arrays.
"""

import math
import time

import bpy
from mathutils import Matrix, Vector
from bpy_extras.view3d_utils import (
    location_3d_to_region_2d,
    region_2d_to_origin_3d,
    region_2d_to_vector_3d,
)

from .base_tool import SUBaseTool
from ..core.overlay_renderer import GhostRenderer
from ..core.snap_engine import make_default_snap_engine, snap_color_for_candidate
from ..core.hud import draw_hud, draw_hint, draw_snap_mouse_label, draw_copy_plus, draw_measurement_hud, HUD_DISTANCE_COLOR
from ..core.array_copy import duplicate_objects_with_delta, select_only

try:
    from ..core import interaction_logger
except Exception:  # pragma: no cover
    interaction_logger = None


CTRL_KEYS = {"LEFT_CTRL", "RIGHT_CTRL", "CTRL", "LEFTCTRL", "RIGHTCTRL"}
ARRAY_KEYS = {"NUMPAD_ASTERIX", "ASTERIX"}
DIVIDE_KEYS = {"NUMPAD_SLASH", "SLASH"}
DIGIT_KEYS = {
    'ZERO': '0', 'ONE': '1', 'TWO': '2', 'THREE': '3', 'FOUR': '4',
    'FIVE': '5', 'SIX': '6', 'SEVEN': '7', 'EIGHT': '8', 'NINE': '9',
    'NUMPAD_0': '0', 'NUMPAD_1': '1', 'NUMPAD_2': '2', 'NUMPAD_3': '3',
    'NUMPAD_4': '4', 'NUMPAD_5': '5', 'NUMPAD_6': '6', 'NUMPAD_7': '7',
    'NUMPAD_8': '8', 'NUMPAD_9': '9',
    'PERIOD': '.', 'NUMPAD_PERIOD': '.', 'MINUS': '-', 'NUMPAD_MINUS': '-',
}

AXES = {
    "X": {
        "normal": Vector((1, 0, 0)),
        "color": (1.0, 0.08, 0.04, 1.0),
        "label": "红轴 X",
    },
    "Y": {
        "normal": Vector((0, 1, 0)),
        "color": (0.05, 1.0, 0.18, 1.0),
        "label": "绿轴 Y",
    },
    "Z": {
        "normal": Vector((0, 0, 1)),
        "color": (0.1, 0.25, 1.0, 1.0),
        "label": "蓝轴 Z",
    },
    "FREE": {
        "normal": Vector((0, 0, 1)),
        "color": (0.68, 0.68, 0.68, 1.0),
        "label": "任意面",
    },
}


class SURotateTool(SUBaseTool):
    bl_idname = "su_mode.rotate_tool"
    bl_label = "SU Rotate Tool"

    def on_invoke(self, context, event):
        self.renderer = GhostRenderer()
        self.snap_engine = make_default_snap_engine(context, pixel_radius=36.0)
        self.objects = [obj for obj in context.selected_objects if obj]
        if not self.objects:
            self.report({'WARNING'}, "请先选择要旋转/复制旋转的对象")
            return False

        self.stage = 0  # 0 center, 1 reference, 2 angle, 3 array-only
        self.center = None
        self.normal = Vector((0, 0, 1))
        self.axis_key = "Z"
        self.axis_lock = None
        self.reference_vec = None
        self.current_vec = None
        self.angle = 0.0
        self.copy_mode = False
        self._ctrl_down_latched = bool(getattr(event, "ctrl", False))
        self._last_toggle_time = 0.0
        self._toggle_debounce_seconds = 0.16
        self.original_mats = {obj.name: obj.matrix_world.copy() for obj in self.objects}
        self.current_snap = None
        self.hover_point = self._selection_center()
        self.mouse_x = int(getattr(event, "mouse_region_x", 40) or 40)
        self.mouse_y = int(getattr(event, "mouse_region_y", 80) or 80)
        self.angle_buffer = ""
        self.array_mode = None
        self.array_buffer = ""
        self.last_copy_angle = None
        self.last_copy_objects = []
        self.last_copy_original_mats = {}
        self.last_rotation_center = None
        self.last_rotation_normal = None
        self._preview_copies = []
        self._update_hover_plane(context, event)
        self._update_status(context)
        self._log(context, "invoke", {"objects": [o.name for o in self.objects]})
        self._redraw(context)
        return True

    # ------------------------------------------------------------------
    # Basics
    # ------------------------------------------------------------------

    def _redraw(self, context):
        try:
            if context.area:
                context.area.tag_redraw()
            for area in context.screen.areas:
                if area.type == 'VIEW_3D':
                    area.tag_redraw()
        except Exception:
            pass

    def _remember_mouse(self, event):
        try:
            self.mouse_x = int(getattr(event, "mouse_region_x", self.mouse_x))
            self.mouse_y = int(getattr(event, "mouse_region_y", self.mouse_y))
        except Exception:
            pass

    def _selection_center(self):
        pts = []
        for obj in self.objects:
            try:
                mw = obj.matrix_world
                pts.extend([mw @ Vector(corner) for corner in obj.bound_box])
            except Exception:
                try:
                    pts.append(obj.matrix_world.translation.copy())
                except Exception:
                    pass
        if not pts:
            return Vector((0, 0, 0))
        return sum(pts, Vector()) / len(pts)

    def _selection_radius(self):
        center = getattr(self, "center", None) or self._selection_center()
        radius = 1.0
        for obj in self.objects:
            try:
                for c in obj.bound_box:
                    radius = max(radius, (obj.matrix_world @ Vector(c) - center).length)
            except Exception:
                pass
        return max(radius, 1.0)

    def _dynamic_radius(self, context):
        base = max(self._selection_radius() * 0.42, 0.35)
        try:
            vd = float(getattr(context.region_data, "view_distance", 0.0) or 0.0)
            if vd > 0:
                base = max(base, vd * 0.055)
        except Exception:
            pass
        return min(max(base, 0.25), max(self._selection_radius() * 2.0, base))

    def _basis_from_normal(self, normal):
        n = Vector(normal)
        if n.length <= 1e-9:
            n = Vector((0, 0, 1))
        n.normalize()
        ref = Vector((0, 0, 1)) if abs(n.dot(Vector((0, 0, 1)))) < 0.92 else Vector((1, 0, 0))
        u = ref.cross(n)
        if u.length <= 1e-9:
            u = Vector((1, 0, 0))
        u.normalize()
        v = n.cross(u)
        if v.length <= 1e-9:
            v = Vector((0, 1, 0))
        v.normalize()
        return u, v

    def _axis_from_normal(self, normal):
        n = Vector(normal)
        if n.length <= 1e-9:
            return "FREE", AXES["FREE"]["color"], AXES["FREE"]["label"]
        n.normalize()
        best_axis = "FREE"
        best_dot = 0.0
        for key in ("X", "Y", "Z"):
            d = abs(n.dot(AXES[key]["normal"]))
            if d > best_dot:
                best_axis, best_dot = key, d
        if best_dot >= 0.92:
            return best_axis, AXES[best_axis]["color"], AXES[best_axis]["label"]
        return "FREE", AXES["FREE"]["color"], AXES["FREE"]["label"]

    def _ray(self, context, event=None):
        xy = (float(getattr(event, "mouse_region_x", self.mouse_x)), float(getattr(event, "mouse_region_y", self.mouse_y))) if event else (float(self.mouse_x), float(self.mouse_y))
        try:
            ro = region_2d_to_origin_3d(context.region, context.region_data, xy)
            rd = region_2d_to_vector_3d(context.region, context.region_data, xy).normalized()
            return ro, rd, xy
        except Exception:
            return None, None, xy

    def _mouse_point_on_plane(self, context, point, normal, event=None, snap_first=True):
        if snap_first and getattr(self, "current_snap", None) is not None:
            try:
                p = Vector(self.current_snap.world)
                n = Vector(normal).normalized()
                return p - n * (p - point).dot(n)
            except Exception:
                pass
        ro, rd, _ = self._ray(context, event)
        if ro is not None and rd is not None:
            n = Vector(normal)
            if n.length > 1e-9:
                n.normalize()
                denom = rd.dot(n)
                if abs(denom) > 1e-9:
                    t = (Vector(point) - ro).dot(n) / denom
                    if t >= 0:
                        return ro + rd * t
        return Vector(point)

    def _raycast_face(self, context, event=None):
        ro, rd, _ = self._ray(context, event)
        if ro is None or rd is None:
            return None
        try:
            deps = context.evaluated_depsgraph_get()
            hit, loc, normal, face_index, obj, matrix = context.scene.ray_cast(deps, ro, rd, distance=100000.0)
            if hit:
                # scene.ray_cast returns world normal in modern Blender. Normalize anyway.
                n = Vector(normal)
                if n.length > 1e-9:
                    n.normalize()
                return Vector(loc), n, obj, face_index
        except Exception:
            pass
        return None

    def _update_hover_plane(self, context, event):
        self._remember_mouse(event)
        mouse_xy = (self.mouse_x, self.mouse_y)
        try:
            self.current_snap = self.snap_engine.find_nearest(context, mouse_xy)
        except Exception:
            self.current_snap = None

        if self.axis_lock in ("X", "Y", "Z"):
            self.normal = AXES[self.axis_lock]["normal"].copy()
            self.axis_key = self.axis_lock
            if self.current_snap:
                self.hover_point = self.current_snap.world.copy()
            else:
                self.hover_point = self._mouse_point_on_plane(context, self._selection_center(), self.normal, event, snap_first=False)
            return

        hit = self._raycast_face(context, event)
        if hit:
            loc, n, obj, face_index = hit
            self.normal = n.copy()
            self.axis_key = self._axis_from_normal(n)[0]
            # Prefer actual snap point for center placement, but keep face normal.
            self.hover_point = self.current_snap.world.copy() if self.current_snap else loc.copy()
            return

        # No face under mouse: keep a stable world Z protractor unless locked.
        self.normal = Vector((0, 0, 1))
        self.axis_key = "Z"
        if self.current_snap:
            self.hover_point = self.current_snap.world.copy()
        else:
            self.hover_point = self._mouse_point_on_plane(context, self._selection_center(), self.normal, event, snap_first=False)

    def _current_color_label(self):
        key, color, label = self._axis_from_normal(self.normal)
        if self.axis_lock in ("X", "Y", "Z"):
            key = self.axis_lock
            color = AXES[key]["color"]
            label = AXES[key]["label"]
        return color, label

    # ------------------------------------------------------------------
    # Rotation math
    # ------------------------------------------------------------------

    def _vector_from_center(self, context, event=None):
        p = self._mouse_point_on_plane(context, self.center, self.normal, event, snap_first=True)
        v = p - self.center
        # Remove small numerical component normal to plane.
        n = self.normal.normalized()
        v = v - n * v.dot(n)
        if v.length <= 1e-9:
            return None
        v.normalize()
        return v

    def _signed_angle(self, ref, cur):
        ref = Vector(ref).normalized()
        cur = Vector(cur).normalized()
        n = Vector(self.normal).normalized()
        # atan2 gives signed angle around n.
        return math.atan2(n.dot(ref.cross(cur)), max(-1.0, min(1.0, ref.dot(cur))))

    def _rotation_matrix(self, angle=None):
        angle = self.angle if angle is None else float(angle)
        n = Vector(self.normal)
        if n.length <= 1e-9:
            n = Vector((0, 0, 1))
        n.normalize()
        return Matrix.Translation(self.center) @ Matrix.Rotation(angle, 4, n) @ Matrix.Translation(-self.center)

    def _apply_preview_rotation(self, context, angle):
        self.angle = float(angle)
        if self.copy_mode:
            self._redraw(context)
            return
        rm = self._rotation_matrix(self.angle)
        for obj in self.objects:
            old = self.original_mats.get(obj.name)
            if old is not None:
                try:
                    obj.matrix_world = rm @ old
                except Exception:
                    pass
        self._redraw(context)

    def _restore_originals(self):
        for obj in self.objects:
            old = self.original_mats.get(obj.name)
            if old is not None:
                try:
                    obj.matrix_world = old.copy()
                except Exception:
                    pass

    def _create_rotated_copies(self, context, angle, suffix="Rotate"):
        created = duplicate_objects_with_delta(context, self.objects, self.original_mats, Vector((0, 0, 0)), name_suffix=suffix)
        rm = self._rotation_matrix(angle)
        for obj in created:
            # The copy was created from the original matrix. Use its current matrix
            # as source, then apply the same world-space rotation.
            try:
                obj.matrix_world = rm @ obj.matrix_world
            except Exception:
                pass
        return created

    def _finish_rotation(self, context):
        if self.copy_mode:
            created = self._create_rotated_copies(context, self.angle, suffix="Rotate")
            self.last_copy_objects = created
            self.last_copy_original_mats = {obj.name: mat.copy() for obj, mat in [(o, self.original_mats.get(o.name)) for o in self.objects] if mat is not None}
            self.last_copy_angle = float(self.angle)
            self.last_rotation_center = self.center.copy()
            self.last_rotation_normal = self.normal.copy()
            if created:
                select_only(context, created)
            self.stage = 3
            self.array_mode = None
            self.array_buffer = ""
            self._update_status(context)
            self._log(context, "copy_rotate_confirmed", {"angle_deg": math.degrees(self.angle), "created": [o.name for o in created]})
            try:
                bpy.ops.ed.undo_push(message="SU Rotate Copy")
            except Exception:
                pass
            self._redraw(context)
            return False
        try:
            bpy.ops.ed.undo_push(message="SU Rotate")
        except Exception:
            pass
        self._log(context, "rotate_confirmed", {"angle_deg": math.degrees(self.angle)})
        return True

    def _make_linear_rotation_copies(self, context, extra_count):
        try:
            count = int(extra_count)
        except Exception:
            return []
        if count <= 0 or self.last_copy_angle is None:
            return []
        saved_center = self.center
        saved_normal = self.normal
        self.center = self.last_rotation_center.copy()
        self.normal = self.last_rotation_normal.copy()
        all_created = []
        for i in range(count):
            factor = i + 2
            all_created.extend(self._create_rotated_copies(context, self.last_copy_angle * factor, suffix=f"Rot_{factor:02d}"))
        self.center = saved_center
        self.normal = saved_normal
        if all_created:
            select_only(context, all_created)
            try:
                bpy.ops.ed.undo_push(message="SU Rotate Copy Array")
            except Exception:
                pass
        return all_created

    def _make_divide_rotation_copies(self, context, copy_count):
        try:
            count = int(copy_count)
        except Exception:
            return []
        if count <= 1 or self.last_copy_angle is None:
            return []
        saved_center = self.center
        saved_normal = self.normal
        self.center = self.last_rotation_center.copy()
        self.normal = self.last_rotation_normal.copy()
        all_created = []
        for i in range(1, count):
            all_created.extend(self._create_rotated_copies(context, self.last_copy_angle * (float(i) / float(count)), suffix=f"RotDiv_{i:02d}_of_{count:02d}"))
        self.center = saved_center
        self.normal = saved_normal
        if all_created:
            select_only(context, all_created)
            try:
                bpy.ops.ed.undo_push(message="SU Rotate Divide Array")
            except Exception:
                pass
        return all_created

    # ------------------------------------------------------------------
    # Input / state
    # ------------------------------------------------------------------

    def _event_ctrl_down(self, event):
        if event.type in CTRL_KEYS:
            return event.value != "RELEASE"
        return bool(getattr(event, "ctrl", False))

    def _toggle_copy(self, context, event=None):
        now = time.monotonic()
        if now - self._last_toggle_time < self._toggle_debounce_seconds:
            return False
        self.copy_mode = not self.copy_mode
        self._last_toggle_time = now
        self._update_status(context)
        self._log(context, "copy_mode_toggled", {"copy_mode": self.copy_mode})
        self._redraw(context)
        return True

    def _consume_ctrl_toggle(self, context, event):
        ctrl_down = self._event_ctrl_down(event)
        if ctrl_down and not self._ctrl_down_latched:
            self._ctrl_down_latched = True
            return self._toggle_copy(context, event=event)
        if not ctrl_down and self._ctrl_down_latched:
            self._ctrl_down_latched = False
        if event.type in CTRL_KEYS and event.value == "PRESS":
            return self._toggle_copy(context, event=event)
        return False

    def _set_axis_lock(self, context, axis):
        if axis not in ("X", "Y", "Z"):
            return
        self.axis_lock = axis if self.axis_lock != axis else None
        if self.axis_lock:
            self.normal = AXES[self.axis_lock]["normal"].copy()
            self.axis_key = self.axis_lock
        self._update_status(context)
        self._log(context, "axis_lock", {"axis_lock": self.axis_lock})
        self._redraw(context)

    def _handle_angle_input(self, context, event):
        if event.value != 'PRESS':
            return False
        if event.type in DIGIT_KEYS:
            self.angle_buffer += DIGIT_KEYS[event.type]
            self._update_status(context)
            self._redraw(context)
            return True
        if event.type == 'BACK_SPACE' and self.angle_buffer:
            self.angle_buffer = self.angle_buffer[:-1]
            self._update_status(context)
            self._redraw(context)
            return True
        return False

    def _parse_angle_buffer(self):
        if not self.angle_buffer:
            return None
        try:
            return math.radians(float(self.angle_buffer))
        except Exception:
            return None

    def _handle_array_input(self, context, event):
        if self.stage != 3 or event.value != 'PRESS':
            return False
        if event.type in ARRAY_KEYS:
            self.array_mode = "MULTIPLY"
            self.array_buffer = ""
            self._update_status(context)
            self._redraw(context)
            return True
        if event.type in DIVIDE_KEYS:
            self.array_mode = "DIVIDE"
            self.array_buffer = ""
            self._update_status(context)
            self._redraw(context)
            return True
        if self.array_mode and event.type in DIGIT_KEYS:
            self.array_buffer += DIGIT_KEYS[event.type]
            self._update_status(context)
            self._redraw(context)
            return True
        if self.array_mode and event.type == 'BACK_SPACE' and self.array_buffer:
            self.array_buffer = self.array_buffer[:-1]
            self._update_status(context)
            self._redraw(context)
            return True
        return False

    def _commit_array_if_needed(self, context):
        if self.stage != 3 or not self.array_mode or not self.array_buffer:
            return True
        if self.array_mode == "MULTIPLY":
            created = self._make_linear_rotation_copies(context, self.array_buffer)
            self._log(context, "rotate_array_multiply", {"count": self.array_buffer, "created": [o.name for o in created]})
        else:
            created = self._make_divide_rotation_copies(context, self.array_buffer)
            self._log(context, "rotate_array_divide", {"count": self.array_buffer, "created": [o.name for o in created]})
        return True

    # ------------------------------------------------------------------
    # Modal hooks
    # ------------------------------------------------------------------

    def on_modal(self, context, event):
        self._remember_mouse(event)
        if self._consume_ctrl_toggle(context, event):
            return {'RUNNING_MODAL'}
        if event.value == 'PRESS':
            if event.type == 'X':
                self._set_axis_lock(context, "X")
                return {'RUNNING_MODAL'}
            if event.type == 'Y':
                self._set_axis_lock(context, "Y")
                return {'RUNNING_MODAL'}
            if event.type == 'Z':
                self._set_axis_lock(context, "Z")
                return {'RUNNING_MODAL'}
            if event.type == 'RIGHT_ARROW':
                self._set_axis_lock(context, "X")
                return {'RUNNING_MODAL'}
            if event.type == 'LEFT_ARROW':
                self._set_axis_lock(context, "Y")
                return {'RUNNING_MODAL'}
            if event.type == 'UP_ARROW':
                self._set_axis_lock(context, "Z")
                return {'RUNNING_MODAL'}
        if self._handle_array_input(context, event):
            return {'RUNNING_MODAL'}
        if self.stage == 2 and self._handle_angle_input(context, event):
            return {'RUNNING_MODAL'}
        if event.type == 'MOUSEMOVE':
            if self.stage == 0:
                self._update_hover_plane(context, event)
            elif self.stage == 1:
                try:
                    self.current_snap = self.snap_engine.find_nearest(context, (self.mouse_x, self.mouse_y))
                except Exception:
                    self.current_snap = None
                self.current_vec = self._vector_from_center(context, event)
            elif self.stage == 2:
                try:
                    self.current_snap = self.snap_engine.find_nearest(context, (self.mouse_x, self.mouse_y))
                except Exception:
                    self.current_snap = None
                cur = self._vector_from_center(context, event)
                if cur is not None and self.reference_vec is not None and not self.angle_buffer:
                    self.current_vec = cur
                    self._apply_preview_rotation(context, self._signed_angle(self.reference_vec, cur))
            self._update_status(context)
            self._redraw(context)
        return {'RUNNING_MODAL'}

    def on_confirm(self, context, event):
        self._remember_mouse(event)
        if self.stage == 3:
            return self._commit_array_if_needed(context)

        if self.stage == 0:
            self._update_hover_plane(context, event)
            self.center = self.hover_point.copy()
            if self.axis_lock:
                self.normal = AXES[self.axis_lock]["normal"].copy()
                self.axis_key = self.axis_lock
            else:
                self.axis_key = self._axis_from_normal(self.normal)[0]
            self.stage = 1
            self._log(context, "center_set", {"center": list(self.center), "axis": self.axis_key})
            self._update_status(context)
            self._redraw(context)
            return False

        if self.stage == 1:
            try:
                self.current_snap = self.snap_engine.find_nearest(context, (self.mouse_x, self.mouse_y))
            except Exception:
                self.current_snap = None
            vec = self._vector_from_center(context, event)
            if vec is None:
                self.report({'WARNING'}, "请指定旋转参考方向")
                return False
            self.reference_vec = vec
            self.current_vec = vec.copy()
            self.stage = 2
            self._log(context, "reference_set", {"reference_vec": list(vec)})
            self._update_status(context)
            self._redraw(context)
            return False

        if self.stage == 2:
            numeric_angle = self._parse_angle_buffer()
            if numeric_angle is not None:
                self._apply_preview_rotation(context, numeric_angle)
            return self._finish_rotation(context)

        return True

    def on_cancel(self, context, event):
        self._restore_originals()
        self._log(context, "cancel", {})

    def on_cleanup(self, context):
        try:
            context.window.cursor_modal_restore()
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Overlay / HUD
    # ------------------------------------------------------------------

    def _draw_circle(self, context, center, normal, radius, color, segments=72):
        u, v = self._basis_from_normal(normal)
        pts = []
        for i in range(segments + 1):
            a = (math.tau * i) / segments
            pts.append(center + u * math.cos(a) * radius + v * math.sin(a) * radius)
        self.renderer.draw_2d_lines(pts, color=color, line_width=2.0)
        # inner ring
        pts2 = []
        for i in range(segments + 1):
            a = (math.tau * i) / segments
            pts2.append(center + u * math.cos(a) * radius * 0.58 + v * math.sin(a) * radius * 0.58)
        self.renderer.draw_2d_lines(pts2, color=color, line_width=1.2)
        # tick marks
        for i in range(36):
            a = (math.tau * i) / 36
            outer = center + u * math.cos(a) * radius + v * math.sin(a) * radius
            inner_factor = 0.88 if i % 3 else 0.80
            inner = center + u * math.cos(a) * radius * inner_factor + v * math.sin(a) * radius * inner_factor
            self.renderer.draw_2d_lines([inner, outer], color=color, line_width=1.1)
        # center cross
        r = radius * 0.05
        self.renderer.draw_2d_lines([center - u * r, center + u * r], color=color, line_width=1.4)
        self.renderer.draw_2d_lines([center - v * r, center + v * r], color=color, line_width=1.4)

    def _draw_vector(self, center, vec, radius, color, width=2.0):
        if vec is None:
            return
        try:
            v = Vector(vec).normalized()
            self.renderer.draw_2d_lines([center, center + v * radius], color=color, line_width=width)
        except Exception:
            pass

    def _draw_snap_marker(self, context, snap):
        if not snap:
            return
        try:
            c = snap_color_for_candidate(snap)
            p = snap.world
            # small screen-facing cross using view axes approximated from camera basis.
            rv3d = context.region_data
            view_right = Vector((1, 0, 0))
            view_up = Vector((0, 1, 0))
            try:
                inv = rv3d.view_matrix.inverted().to_3x3()
                view_right = (inv @ Vector((1, 0, 0))).normalized()
                view_up = (inv @ Vector((0, 1, 0))).normalized()
            except Exception:
                pass
            s = max(self._dynamic_radius(context) * 0.045, 0.03)
            self.renderer.draw_2d_lines([p - view_right * s, p + view_right * s], color=c, line_width=2.5)
            self.renderer.draw_2d_lines([p - view_up * s, p + view_up * s], color=c, line_width=2.5)
        except Exception:
            pass

    def _draw_copy_preview_boxes(self, context):
        if not self.copy_mode or self.stage != 2 or self.center is None:
            return
        rm = self._rotation_matrix(self.angle)
        color = (0.0, 1.0, 1.0, 0.9)
        for obj in self.objects:
            old = self.original_mats.get(obj.name)
            if old is None:
                continue
            try:
                pts = [rm @ (old @ Vector(c)) for c in obj.bound_box]
                edges = [
                    (0, 1), (1, 2), (2, 3), (3, 0),
                    (4, 5), (5, 6), (6, 7), (7, 4),
                    (0, 4), (1, 5), (2, 6), (3, 7),
                ]
                for a, b in edges:
                    self.renderer.draw_2d_lines([pts[a], pts[b]], color=color, line_width=1.6)
            except Exception:
                pass

    def draw_overlay_3d(self, context):
        if not hasattr(self, "renderer"):
            return
        center = self.center if self.stage >= 1 and self.center is not None else self.hover_point
        normal = self.normal
        color, label = self._current_color_label()
        radius = self._dynamic_radius(context)
        self._draw_circle(context, center, normal, radius, color)
        if self.stage >= 1:
            self._draw_vector(center, self.reference_vec, radius, (1.0, 1.0, 1.0, 0.9), width=1.8)
        if self.stage >= 2:
            self._draw_vector(center, self.current_vec, radius, color, width=2.6)
            self._draw_copy_preview_boxes(context)
        self._draw_snap_marker(context, self.current_snap)

    def draw_overlay_2d(self, context):
        color, axis_label = self._current_color_label()
        stage_label = {0: "指定旋转中心", 1: "指定参考方向", 2: "指定旋转角度", 3: "输入 *n 或 /n"}.get(self.stage, "旋转")
        mode = "旋转复制" if self.copy_mode else "旋转"
        angle_txt = ""
        if self.stage == 2:
            if self.angle_buffer:
                angle_txt = f"角度 {self.angle_buffer}°"
            else:
                angle_txt = f"角度 {math.degrees(self.angle):.1f}°"
        if self.stage == 3 and self.array_mode:
            prefix = "*" if self.array_mode == "MULTIPLY" else "/"
            angle_txt = f"阵列 {prefix}{self.array_buffer}"
        if self.stage == 2 and angle_txt:
            draw_measurement_hud(self.renderer, "旋转角度", angle_txt.replace("角度 ", ""), mode, axis_label, stage_label, value_color=HUD_DISTANCE_COLOR)
        elif self.stage == 3 and angle_txt:
            draw_measurement_hud(self.renderer, "阵列", angle_txt.replace("阵列 ", ""), mode, axis_label, stage_label, value_color=HUD_DISTANCE_COLOR)
        else:
            draw_hud(self.renderer, mode, axis_label, stage_label, angle_txt, color=color)
        if self.stage == 0:
            draw_hint(self.renderer, "鼠标靠近面会自动识别旋转轴；X/Y/Z 或方向键锁轴；Ctrl 复制")
        elif self.stage == 3:
            draw_hint(self.renderer, "复制旋转后可输入 *n 继续复制，或 /n 等分复制；点击/Enter 退出")
        else:
            draw_hint(self.renderer, "吸附特殊点确定中心/方向；可直接输入角度；Ctrl 切换复制")
        if self.copy_mode:
            draw_copy_plus(self.renderer, self.mouse_x, self.mouse_y)
        if self.current_snap:
            draw_snap_mouse_label(self.renderer, self.current_snap, mouse_x=self.mouse_x, mouse_y=self.mouse_y, y_offset=20)

    def _update_status(self, context):
        color, axis_label = self._current_color_label()
        stage_label = {0: "点击旋转中心", 1: "点击参考方向", 2: "点击目标方向/输入角度", 3: "输入 *n 或 /n"}.get(self.stage, "旋转")
        copy = "复制旋转" if self.copy_mode else "旋转"
        extra = ""
        if self.stage == 2:
            extra = f" | 角度 {math.degrees(self.angle):.1f}°"
        if self.stage == 3 and self.array_mode:
            extra = f" | 阵列 {'*' if self.array_mode == 'MULTIPLY' else '/'}{self.array_buffer}"
        try:
            context.workspace.status_text_set(f"{copy}：{stage_label} | {axis_label}{extra} | Ctrl复制 | X/Y/Z锁轴")
        except Exception:
            pass

    def _log(self, context, action, data=None):
        if interaction_logger is None:
            return
        payload = {
            "stage": self.stage,
            "copy_mode": self.copy_mode,
            "axis_key": self.axis_key,
            "axis_lock": self.axis_lock,
            "angle_deg": math.degrees(self.angle) if getattr(self, "angle", None) is not None else 0,
        }
        if data:
            payload.update(data)
        try:
            interaction_logger.log(context, "rotate_tool", action, payload)
        except Exception:
            pass


classes = (SURotateTool,)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
