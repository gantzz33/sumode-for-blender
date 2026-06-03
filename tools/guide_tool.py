# su_modeling_mode/tools/guide_tool.py
# -*- coding: utf-8 -*-
"""SU Guide Tool

A practical SketchUp-style Tape Measure / Guide tool:
- Click a start/reference point;
- Move to define direction, or type a distance to lock length/direction;
- Click/Enter to create a guide line;
- Click an object edge/midpoint and drag out to create a parallel offset guide;
- Created guides are lightweight grey Curve guide lines and participate in SU snapping;
- Object/group Move can snap to guide lines, and selected guide lines can Move-snap to model geometry.
"""

import bpy
from mathutils import Vector
from bpy_extras.view3d_utils import region_2d_to_origin_3d, region_2d_to_vector_3d

from .base_tool import SUBaseTool
from ..core.overlay_renderer import GhostRenderer
from ..core.hud import draw_hud, draw_measurement_hud, HUD_DISTANCE_COLOR
from ..core.snap_engine import make_default_snap_engine, SNAP_EDGE_MID, SNAP_EDGE_POINT
from ..core.numeric_input import NumericInput
from ..core.guides import create_guide_line, get_guide_color, apply_guide_color_to_scene
try:
    from ..core import interaction_logger
except Exception:
    interaction_logger = None
try:
    from ..preferences import format_length_value
except Exception:
    def format_length_value(value_m, context=None, precision=0):
        return f"{value_m:.3f}m"


GUIDE_EXTENT = 1000.0  # meters each side; effectively infinite for modeling use.


class SUGuideTool(SUBaseTool):
    bl_idname = "su_mode.guide_tool"
    bl_label = "SU Guide Tool"

    def on_invoke(self, context, event):
        self.renderer = GhostRenderer()
        self.snap_engine = make_default_snap_engine(context, pixel_radius=32.0)
        self.num_input = NumericInput()
        self.stage = 0
        self.base = None
        self.target = None
        self.current_snap = None
        self.axis_lock = None
        self.shift_down = False
        self.guide_mode = "FREE"
        self.edge_ref = None
        self.offset_vec = Vector((0, 0, 0))
        self._ctrl_down = bool(getattr(event, "ctrl", False))
        self._update_status(context)
        self._redraw(context)
        return True

    def _redraw(self, context):
        try:
            if context.area:
                context.area.tag_redraw()
            for area in context.screen.areas:
                if area.type == "VIEW_3D":
                    area.tag_redraw()
        except Exception:
            pass

    def _log(self, context, action, data=None):
        if interaction_logger is None:
            return
        try:
            interaction_logger.log(context, "guide_tool", action, data or {})
        except Exception:
            pass

    def _update_status(self, context):
        if self.stage == 0:
            context.workspace.status_text_set("参考线：点击参考点/起点；点到边上可拖出平行参考线")
        else:
            if self.guide_mode == "EDGE_OFFSET":
                context.workspace.status_text_set("参考线：从边拖出平行参考线 | 可输入偏移距离 | 点击确认")
            else:
                context.workspace.status_text_set("参考线：点击方向点或输入距离 | X/Y/Z锁轴 | Shift临时自由")

    def _ray_from_mouse(self, context, event):
        mouse = (event.mouse_region_x, event.mouse_region_y)
        ro = region_2d_to_origin_3d(context.region, context.region_data, mouse)
        rd = region_2d_to_vector_3d(context.region, context.region_data, mouse).normalized()
        return ro, rd

    def _mouse_point(self, context, event):
        mouse = (event.mouse_region_x, event.mouse_region_y)
        self.current_snap = self.snap_engine.find_nearest(context, mouse)
        if self.current_snap:
            return self.current_snap.world.copy()

        ro, rd = self._ray_from_mouse(context, event)
        z = self.base.z if self.base else 0.0
        den = rd.z
        if abs(den) < 1e-9:
            return ro + rd * 10
        return ro + rd * ((z - ro.z) / den)

    def _raw_mouse_point(self, context, event):
        ro, rd = self._ray_from_mouse(context, event)
        z = self.base.z if self.base else 0.0
        den = rd.z
        if abs(den) < 1e-9:
            return ro + rd * 10
        return ro + rd * ((z - ro.z) / den)

    def _edge_ref_from_snap(self, snap):
        if snap is None or getattr(snap, "type", None) not in {SNAP_EDGE_MID, SNAP_EDGE_POINT}:
            return None
        try:
            obj = bpy.data.objects.get(getattr(snap, "obj_name", ""))
            if obj is None or obj.type != "MESH":
                return None
            edge_index = int(getattr(snap, "element_index", -1))
            if edge_index < 0 or edge_index >= len(obj.data.edges):
                return None
            edge = obj.data.edges[edge_index]
            v0 = obj.matrix_world @ obj.data.vertices[edge.vertices[0]].co
            v1 = obj.matrix_world @ obj.data.vertices[edge.vertices[1]].co
            if (v1 - v0).length <= 1e-9:
                return None
            return {
                "obj_name": obj.name,
                "edge_index": edge_index,
                "v0": v0.copy(),
                "v1": v1.copy(),
            }
        except Exception:
            return None

    def _edge_offset_from_point(self, p):
        if not self.edge_ref:
            return Vector((0, 0, 0))
        v0 = self.edge_ref["v0"]
        v1 = self.edge_ref["v1"]
        edge = v1 - v0
        if edge.length <= 1e-9:
            return Vector((0, 0, 0))
        t = (p - v0).dot(edge) / edge.length_squared
        closest = v0 + edge * t
        return p - closest

    def _fallback_edge_offset_dir(self):
        if not self.edge_ref:
            return Vector((0, 1, 0))
        edge = self.edge_ref["v1"] - self.edge_ref["v0"]
        if edge.length <= 1e-9:
            return Vector((0, 1, 0))
        edge.normalize()
        # Prefer a horizontal perpendicular for the common architectural/top-view case.
        z = Vector((0, 0, 1))
        d = z.cross(edge)
        if d.length <= 1e-9:
            d = Vector((1, 0, 0)).cross(edge)
        if d.length <= 1e-9:
            d = Vector((0, 1, 0))
        d.normalize()
        return d

    def _axis_vector(self):
        if self.axis_lock == "X":
            return Vector((1, 0, 0))
        if self.axis_lock == "Y":
            return Vector((0, 1, 0))
        if self.axis_lock == "Z":
            return Vector((0, 0, 1))
        return None

    def _apply_axis_lock(self, delta):
        if self.shift_down:
            return delta
        axis = self._axis_vector()
        if axis is None:
            return delta
        return axis * delta.dot(axis)

    def _update_preview(self, context, event=None, use_numeric=False):
        if self.stage != 1 or self.base is None:
            return

        if self.guide_mode == "EDGE_OFFSET" and self.edge_ref:
            if event is not None:
                mouse = (event.mouse_region_x, event.mouse_region_y)
                # Keep snap label fresh, but use raw mouse location for the offset
                # so the source edge does not keep pulling the offset back to zero.
                try:
                    self.current_snap = self.snap_engine.find_nearest(context, mouse)
                except Exception:
                    self.current_snap = None
                self.offset_vec = self._edge_offset_from_point(self._raw_mouse_point(context, event))
                self.target = ((self.edge_ref["v0"] + self.edge_ref["v1"]) * 0.5) + self.offset_vec

            if use_numeric and self.num_input.is_active and self.num_input.buffer:
                length = self.num_input.parse_length(context)
                if length is not None:
                    direction = self.offset_vec.copy()
                    if direction.length <= 1e-9:
                        direction = self._fallback_edge_offset_dir()
                    else:
                        direction.normalize()
                    self.offset_vec = direction * length
                    self.target = ((self.edge_ref["v0"] + self.edge_ref["v1"]) * 0.5) + self.offset_vec
            return

        if event is not None:
            p = self._mouse_point(context, event)
            delta = self._apply_axis_lock(p - self.base)
            self.target = self.base + delta
        if use_numeric and self.num_input.is_active and self.num_input.buffer:
            length = self.num_input.parse_length(context)
            if length is not None:
                direction = (self.target - self.base) if self.target is not None else Vector((1, 0, 0))
                if direction.length <= 1e-9:
                    direction = self._axis_vector() or Vector((1, 0, 0))
                direction.normalize()
                self.target = self.base + direction * length

    def _guide_endpoints(self):
        if self.guide_mode == "EDGE_OFFSET" and self.edge_ref:
            v0 = self.edge_ref["v0"]
            v1 = self.edge_ref["v1"]
            direction = v1 - v0
            if direction.length <= 1e-9:
                return None, None
            direction.normalize()
            offset = self.offset_vec.copy()
            if offset.length <= 1e-9:
                return None, None
            return v0 + offset - direction * GUIDE_EXTENT, v1 + offset + direction * GUIDE_EXTENT

        if self.base is None or self.target is None:
            return None, None
        direction = self.target - self.base
        if direction.length <= 1e-9:
            direction = self._axis_vector() or Vector((1, 0, 0))
        direction.normalize()
        return self.base - direction * GUIDE_EXTENT, self.base + direction * GUIDE_EXTENT

    def _create_guides_on_confirm(self, context):
        try:
            return bool(getattr(context.window_manager, "su_guide_create_on_confirm"))
        except Exception:
            try:
                return bool(context.window_manager.get("su_guide_create_on_confirm", True))
            except Exception:
                return True

    def _commit_guide(self, context):
        p0, p1 = self._guide_endpoints()
        if p0 is None or p1 is None:
            return False
        committed_mode = self.guide_mode
        committed_offset = self.offset_vec.length if self.offset_vec is not None else 0.0
        measured = (self.target - self.base).length if (self.base is not None and self.target is not None and self.guide_mode != "EDGE_OFFSET") else committed_offset

        obj = None
        if self._create_guides_on_confirm(context):
            obj = create_guide_line(context, p0, p1)
            if obj is None:
                self.report({'WARNING'}, "参考线创建失败")
                return False
            try:
                apply_guide_color_to_scene(context)
            except Exception:
                pass
            try:
                bpy.ops.ed.undo_push(message="SU Guide Line")
            except Exception:
                pass
            self.report({'INFO'}, "已创建 SU 参考线")
        else:
            self.report({'INFO'}, f"测量距离：{format_length_value(measured, context, precision=2)}")

        guide_debug = {
            "mode": committed_mode,
            "offset": committed_offset,
            "measured_distance": measured,
            "create_guide": bool(obj is not None),
            "obj_name": getattr(obj, "name", "") if obj is not None else "",
            "obj_type": getattr(obj, "type", "") if obj is not None else "",
            "p0": tuple(float(x) for x in p0),
            "p1": tuple(float(x) for x in p1),
        }
        if obj is not None:
            try:
                guide_debug.update({
                    "hide_viewport": bool(getattr(obj, "hide_viewport", False)),
                    "hide_render": bool(getattr(obj, "hide_render", False)),
                    "visible_get": bool(obj.visible_get()),
                    "collection_names": [c.name for c in getattr(obj, "users_collection", [])],
                })
            except Exception as e:
                guide_debug["visibility_debug_error"] = str(e)
        self._log(context, "guide_committed", guide_debug)
        self.stage = 0
        self.base = None
        self.target = None
        self.axis_lock = None
        self.guide_mode = "FREE"
        self.edge_ref = None
        self.offset_vec = Vector((0, 0, 0))
        self.num_input = NumericInput()
        self._update_status(context)
        return True

    def on_modal(self, context, event):
        self.shift_down = bool(getattr(event, "shift", False))

        ctrl_now = bool(getattr(event, "ctrl", False)) or (event.type in {"LEFT_CTRL", "RIGHT_CTRL"} and event.value == "PRESS")
        if ctrl_now and not getattr(self, "_ctrl_down", False):
            try:
                current = bool(getattr(context.window_manager, "su_guide_create_on_confirm"))
                setattr(context.window_manager, "su_guide_create_on_confirm", not current)
                self.report({'INFO'}, "参考线模式：创建参考线" if not current else "参考线模式：仅测量")
                self._redraw(context)
            except Exception:
                pass
        self._ctrl_down = ctrl_now

        if event.value == "PRESS" and event.type in {"X", "Y", "Z"} and self.stage == 1:
            self.axis_lock = None if self.axis_lock == event.type else event.type
            self._update_preview(context, event=None, use_numeric=True)
            self._redraw(context)
            return {'RUNNING_MODAL'}

        if event.value == "PRESS" and event.type == "BACK_SPACE":
            if self.stage == 1 and self.num_input.is_active and self.num_input.buffer:
                self.num_input.handle_event(event)
                self._update_preview(context, event=None, use_numeric=True)
            else:
                self.stage = 0
                self.base = None
                self.target = None
                self.axis_lock = None
                self.guide_mode = "FREE"
                self.edge_ref = None
                self.offset_vec = Vector((0, 0, 0))
                self.num_input = NumericInput()
                self._update_status(context)
            self._redraw(context)
            return {'RUNNING_MODAL'}

        if self.stage == 1 and self.num_input.handle_event(event):
            self._update_preview(context, event=None, use_numeric=True)
            self._redraw(context)
            return {'RUNNING_MODAL'}

        if event.type == "MOUSEMOVE":
            if self.stage == 0:
                self._mouse_point(context, event)
            else:
                self._update_preview(context, event)
            self._redraw(context)
            return {'RUNNING_MODAL'}

        return {'RUNNING_MODAL'}

    def on_confirm(self, context, event):
        if self.stage == 0:
            self.base = self._mouse_point(context, event)
            self.target = self.base.copy()
            self.edge_ref = self._edge_ref_from_snap(self.current_snap)
            if self.edge_ref:
                self.guide_mode = "EDGE_OFFSET"
                self.offset_vec = Vector((0, 0, 0))
                self.base = (self.edge_ref["v0"] + self.edge_ref["v1"]) * 0.5
                self.target = self.base.copy()
                self._log(context, "edge_offset_started", {
                    "obj_name": self.edge_ref.get("obj_name"),
                    "edge_index": self.edge_ref.get("edge_index"),
                })
            else:
                self.guide_mode = "FREE"
                self.offset_vec = Vector((0, 0, 0))
            self.stage = 1
            self.num_input = NumericInput()
            self._update_status(context)
            self._redraw(context)
            return False

        self._update_preview(context, event, use_numeric=True)
        self._commit_guide(context)
        self._redraw(context)
        return False

    def _draw_cross(self, p, size=0.08, color=(0.2, 1.0, 0.2, 1.0), width=3.0):
        self.renderer.draw_2d_lines([p + Vector((-size, 0, 0)), p + Vector((size, 0, 0))], color=color, line_width=width)
        self.renderer.draw_2d_lines([p + Vector((0, -size, 0)), p + Vector((0, size, 0))], color=color, line_width=width)
        self.renderer.draw_2d_lines([p + Vector((0, 0, -size)), p + Vector((0, 0, size))], color=color, line_width=width)

    def draw_overlay_3d(self, context):
        if not hasattr(self, "renderer"):
            return
        if self.guide_mode == "EDGE_OFFSET" and self.edge_ref:
            self.renderer.draw_2d_lines([self.edge_ref["v0"], self.edge_ref["v1"]], color=(1.0, 0.85, 0.1, 1.0), line_width=4.0)
        elif self.base is not None:
            self._draw_cross(self.base, color=(1.0, 0.85, 0.1, 1.0))
        if self.target is not None and self.base is not None:
            p0, p1 = self._guide_endpoints()
            if p0 is not None:
                # Preview is now a solid grey line too.  Earlier dashed preview
                # made it look like newly created guides were still dashed.
                self.renderer.draw_2d_lines([p0, p1], color=get_guide_color(context), line_width=3.0)
                self._draw_cross(self.target, color=(0.2, 1.0, 0.2, 1.0), width=4.0)
        elif self.current_snap:
            self._draw_cross(self.current_snap.world, color=(0.2, 1.0, 0.2, 1.0), width=4.0)

    def draw_overlay_2d(self, context):
        if not hasattr(self, "renderer"):
            return
        text = "参考线 / 测量 | "
        if self.stage == 0:
            text += "点击参考点/边；Ctrl切换仅测量"
        elif self.guide_mode == "EDGE_OFFSET":
            text += "平行参考线偏移 / 输入距离"
        else:
            text += "点击方向点 / 输入距离 / X Y Z锁轴"
        if self.axis_lock and not self.shift_down:
            text += f" | 锁轴 {self.axis_lock}"
        if self.num_input.is_active and self.num_input.buffer:
            text += f" | 距离 {self.num_input.buffer}"
        elif self.base is not None and self.target is not None:
            try:
                if self.guide_mode == "EDGE_OFFSET":
                    text += f" | 偏移 {format_length_value(self.offset_vec.length, context)}"
                else:
                    text += f" | 距离 {format_length_value((self.target - self.base).length, context)}"
            except Exception:
                pass
        try:
            text += " | 创建参考线" if self._create_guides_on_confirm(context) else " | 仅测量"
        except Exception:
            pass
        if self.current_snap:
            text += f" | {self.current_snap.display_label()}"
        if self.stage != 0:
            try:
                if self.num_input.is_active and self.num_input.buffer:
                    live_value = self.num_input.buffer
                    live_label = "偏移距离" if self.guide_mode == "EDGE_OFFSET" else "测量距离"
                elif self.base is not None and self.target is not None:
                    if self.guide_mode == "EDGE_OFFSET":
                        live_value = format_length_value(self.offset_vec.length, context)
                        live_label = "偏移距离"
                    else:
                        live_value = format_length_value((self.target - self.base).length, context)
                        live_label = "测量距离"
                else:
                    live_value = None
                    live_label = None
                if live_value:
                    hints = []
                    if self.axis_lock and not self.shift_down:
                        hints.append(f"锁轴 {self.axis_lock}")
                    hints.append("创建参考线" if self._create_guides_on_confirm(context) else "仅测量")
                    draw_measurement_hud(self.renderer, live_label, live_value, *hints, value_color=HUD_DISTANCE_COLOR)
                    return
            except Exception:
                pass
        draw_hud(self.renderer, text)


def register():
    bpy.utils.register_class(SUGuideTool)


def unregister():
    bpy.utils.unregister_class(SUGuideTool)
