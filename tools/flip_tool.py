# su_modeling_mode/tools/flip_tool.py
# -*- coding: utf-8 -*-
"""SU Flip Tool

SketchUp-style one-shot Flip/Mirror interaction.

Design notes from SU observation:
- Activating Flip on a selection shows three translucent colored planes.
- The red/green/blue planes are centered on the selected object and grow as the
  view is pulled back, keeping them easy to click at any zoom level.
- Clicking/dragging a plane positions the mirror plane along its axis;
  releasing confirms the reflected transform.  This is intentionally
  *not* a Blender Mirror Modifier workflow.
"""

import bpy
from mathutils import Vector
from mathutils.geometry import intersect_line_line
from bpy_extras.view3d_utils import (
    location_3d_to_region_2d,
    region_2d_to_origin_3d,
    region_2d_to_vector_3d,
)

from .base_tool import SUBaseTool
from ..core.overlay_renderer import GhostRenderer
from ..core.hud import draw_hud, draw_hint, draw_mouse_hint, draw_measurement_hud, HUD_DISTANCE_COLOR
from ..core.array_copy import reflect_objects

try:
    from ..core.interaction_logger import log_event
except Exception:  # pragma: no cover
    def log_event(*args, **kwargs):
        pass


CTRL_KEYS = {"LEFT_CTRL", "RIGHT_CTRL", "CTRL"}
ALT_KEYS = {"LEFT_ALT", "RIGHT_ALT", "ALT"}

AXIS_INFO = {
    "X": {
        "normal": Vector((1, 0, 0)),
        "label": "红轴 X",
        "plane_label": "红色翻转面 / X",
        "color": (1.0, 0.05, 0.02, 1.0),
        "fill": (1.0, 0.05, 0.02, 0.09),
    },
    "Y": {
        "normal": Vector((0, 1, 0)),
        "label": "绿轴 Y",
        "plane_label": "绿色翻转面 / Y",
        "color": (0.05, 1.0, 0.18, 1.0),
        "fill": (0.05, 1.0, 0.18, 0.09),
    },
    "Z": {
        "normal": Vector((0, 0, 1)),
        "label": "蓝轴 Z",
        "plane_label": "蓝色翻转面 / Z",
        "color": (0.1, 0.25, 1.0, 1.0),
        "fill": (0.1, 0.25, 1.0, 0.09),
    },
}


class SUFlipTool(SUBaseTool):
    bl_idname = "su_mode.flip_tool"
    bl_label = "SU Flip Tool"

    def on_invoke(self, context, event):
        self.renderer = GhostRenderer()
        self.objects = [obj for obj in context.selected_objects if obj]
        if not self.objects:
            self.report({'WARNING'}, "请先选择要镜像/翻转的对象")
            return False

        self.copy_mode = False
        self.coord_mode = "WORLD"  # WORLD or LOCAL
        self.hover_axis = "X"
        self.locked_axis = None
        self.dragging_plane = False
        self.drag_axis = None
        self.drag_offset = 0.0
        self._drag_start_axis_param = 0.0
        self._drag_start_offset = 0.0
        self._ctrl_down = bool(getattr(event, "ctrl", False))
        self.pivot = self._selection_center()
        self.object_radius = self._selection_radius()
        self.plane_extent = self._dynamic_plane_extent(context)
        self._last_mouse = (getattr(event, "mouse_region_x", 0), getattr(event, "mouse_region_y", 0))
        self._update_hover_axis(context, event)
        self._update_status(context)
        log_event("flip_tool", "invoke", {
            "objects": [getattr(o, "name", "") for o in self.objects],
            "pivot": list(self.pivot),
            "plane_extent": self.plane_extent,
        })
        self._redraw(context)
        return True

    def _redraw(self, context):
        try:
            if context.area:
                context.area.tag_redraw()
            for area in context.screen.areas:
                if area.type == 'VIEW_3D':
                    area.tag_redraw()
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
        center = getattr(self, "pivot", None) or self._selection_center()
        r = 1.0
        for obj in self.objects:
            try:
                for corner in obj.bound_box:
                    r = max(r, (obj.matrix_world @ Vector(corner) - center).length)
            except Exception:
                pass
        return max(r, 1.0)

    def _dynamic_plane_extent(self, context):
        """Plane size grows when the user zooms out, like SU's visible flip planes.

        We keep a minimum based on the selected object, then add a view-distance
        component so the planes remain clickable at far zoom levels.
        """
        base = max(getattr(self, "object_radius", 1.0) * 1.35, 1.0)
        try:
            rv3d = context.region_data
            view_distance = float(getattr(rv3d, "view_distance", 0.0) or 0.0)
            if view_distance > 0:
                base = max(base, view_distance * 0.22)
        except Exception:
            pass
        # Avoid absurdly tiny/huge extents in pathological views.
        return max(1.0, min(base, max(getattr(self, "object_radius", 1.0) * 8.0, base)))

    def _axis_world(self, axis):
        axis_vec = AXIS_INFO.get(axis, AXIS_INFO["X"])["normal"].copy()
        if self.coord_mode == "LOCAL":
            active = bpy.context.view_layer.objects.active
            if active:
                try:
                    axis_vec = active.matrix_world.to_3x3() @ axis_vec
                except Exception:
                    pass
        if axis_vec.length <= 1e-9:
            axis_vec = AXIS_INFO[axis]["normal"].copy()
        axis_vec.normalize()
        return axis_vec

    def _basis_for_plane(self, axis):
        """Return two world vectors spanning the flip plane for axis normal."""
        if self.coord_mode == "WORLD":
            if axis == "X":
                return Vector((0, 1, 0)), Vector((0, 0, 1))
            if axis == "Y":
                return Vector((1, 0, 0)), Vector((0, 0, 1))
            return Vector((1, 0, 0)), Vector((0, 1, 0))

        # Local mode: span plane by the active object's local axes excluding the normal axis.
        active = bpy.context.view_layer.objects.active
        axes = {
            "X": Vector((1, 0, 0)),
            "Y": Vector((0, 1, 0)),
            "Z": Vector((0, 0, 1)),
        }
        if active:
            try:
                m = active.matrix_world.to_3x3()
                for key in list(axes.keys()):
                    axes[key] = (m @ axes[key]).normalized()
            except Exception:
                pass
        if axis == "X":
            return axes["Y"], axes["Z"]
        if axis == "Y":
            return axes["X"], axes["Z"]
        return axes["X"], axes["Y"]

    def _mirror_plane_center(self, axis=None):
        """Current center of the mirror plane.

        When the user drags a colored Flip plane, only that plane is offset
        along its own axis.  The offset is later used as the reflection plane
        point, matching SU's "drag plane to decide mirrored position" feel.
        """
        axis = axis or getattr(self, "hover_axis", "X") or "X"
        if getattr(self, "dragging_plane", False) and axis == getattr(self, "drag_axis", None):
            return self.pivot + self._axis_world(axis) * float(getattr(self, "drag_offset", 0.0) or 0.0)
        return self.pivot

    def _plane_quad(self, context, axis):
        extent = self._dynamic_plane_extent(context)
        u, v = self._basis_for_plane(axis)
        p = self._mirror_plane_center(axis)
        return [
            p - u * extent - v * extent,
            p + u * extent - v * extent,
            p + u * extent + v * extent,
            p - u * extent + v * extent,
        ]

    def _project_point(self, context, p):
        try:
            q = location_3d_to_region_2d(context.region, context.region_data, p)
            if q is None:
                return None
            return Vector((q.x, q.y))
        except Exception:
            return None

    def _point_in_poly_2d(self, pt, poly):
        inside = False
        j = len(poly) - 1
        for i in range(len(poly)):
            xi, yi = poly[i].x, poly[i].y
            xj, yj = poly[j].x, poly[j].y
            intersect = ((yi > pt.y) != (yj > pt.y)) and (
                pt.x < (xj - xi) * (pt.y - yi) / ((yj - yi) or 1e-9) + xi
            )
            if intersect:
                inside = not inside
            j = i
        return inside

    def _distance_to_poly_center(self, mouse, poly):
        """Distance from mouse to projected polygon center.

        Blender's mathutils.Vector() without values creates a zero-dimensional
        vector.  Adding a 2D screen vector to it can raise a dimension mismatch
        exception.  That exception happened exactly when the mouse entered a
        flip plane, causing the modal tool to clean up and the three SU-style
        planes to disappear.  Always seed with a 2D zero vector here.
        """
        if not poly:
            return 1e9
        try:
            center = Vector((0.0, 0.0))
            for p in poly:
                center += p
            center /= float(len(poly))
            return (mouse - center).length
        except Exception as exc:
            log_event("flip_tool", "poly_center_error", {"error": str(exc)})
            return 1e9

    def _screen_vec_score(self, context, event, axis):
        try:
            pivot_2d = self._project_point(context, self.pivot)
            axis_world = self._axis_world(axis)
            end_2d = self._project_point(context, self.pivot + axis_world * self._dynamic_plane_extent(context) * 0.65)
            if pivot_2d is None or end_2d is None:
                return 1e9
            mouse = Vector((event.mouse_region_x, event.mouse_region_y))
            ab = end_2d - pivot_2d
            ap = mouse - pivot_2d
            if ab.length <= 1e-6 or ap.length <= 1e-6:
                return 1e9
            ab.normalize()
            ap.normalize()
            return 1.0 - abs(ab.dot(ap))
        except Exception:
            return 1e9

    def _update_hover_axis(self, context, event):
        """Update the currently hovered flip plane without ever killing the tool.

        A hover calculation error should only keep the previous axis, not end
        the modal operator.  This is important because the draw handler is
        removed during cleanup, which visually looks like the planes vanish.
        """
        try:
            self._last_mouse = (getattr(event, "mouse_region_x", 0), getattr(event, "mouse_region_y", 0))
            self.plane_extent = self._dynamic_plane_extent(context)
            previous_axis = getattr(self, "hover_axis", "X")
            if self.locked_axis:
                self.hover_axis = self.locked_axis
                return

            mouse = Vector((float(getattr(event, "mouse_region_x", 0)), float(getattr(event, "mouse_region_y", 0))))
            hits = []
            for axis in ("X", "Y", "Z"):
                quad_3d = self._plane_quad(context, axis)
                quad_2d = [self._project_point(context, p) for p in quad_3d]
                if any(p is None for p in quad_2d):
                    continue
                if self._point_in_poly_2d(mouse, quad_2d):
                    hits.append((self._distance_to_poly_center(mouse, quad_2d), axis))
            if hits:
                hits.sort(key=lambda item: item[0])
                self.hover_axis = hits[0][1]
            else:
                scores = [(self._screen_vec_score(context, event, axis), axis) for axis in ("X", "Y", "Z")]
                scores.sort(key=lambda item: item[0])
                self.hover_axis = scores[0][1] if scores else previous_axis

            if self.hover_axis != previous_axis:
                log_event("flip_tool", "hover_axis_changed", {
                    "from": previous_axis,
                    "to": self.hover_axis,
                    "mouse": list(self._last_mouse),
                    "plane_extent": self.plane_extent,
                })
        except Exception as exc:
            # Do not let hover errors collapse the modal tool/draw handler.
            log_event("flip_tool", "hover_update_error", {
                "error": str(exc),
                "event_type": getattr(event, "type", ""),
                "event_value": getattr(event, "value", ""),
            })
            self.hover_axis = getattr(self, "hover_axis", "X") or "X"

    def _mouse_axis_param(self, context, event, axis):
        """Return parameter along an axis line closest to the current mouse ray.

        The line is: pivot + axis_world * t.  We use a true 3D ray/line closest
        point instead of screen-space interpolation so the drag remains stable
        in perspective views and when zoomed far away.
        """
        try:
            region = context.region
            rv3d = context.region_data
            mouse = (float(getattr(event, "mouse_region_x", 0.0)), float(getattr(event, "mouse_region_y", 0.0)))
            ray_origin = region_2d_to_origin_3d(region, rv3d, mouse)
            ray_dir = region_2d_to_vector_3d(region, rv3d, mouse).normalized()
            axis_vec = self._axis_world(axis).normalized()
            axis_p0 = self.pivot
            axis_p1 = self.pivot + axis_vec
            ray_p0 = ray_origin
            ray_p1 = ray_origin + ray_dir * 10000.0
            points = intersect_line_line(axis_p0, axis_p1, ray_p0, ray_p1)
            if points and points[0] is not None:
                closest_axis_point = points[0]
                return (closest_axis_point - self.pivot).dot(axis_vec)
        except Exception as exc:
            log_event("flip_tool", "drag_axis_param_error", {"axis": axis, "error": str(exc)})

        # Fallback: screen-space movement along projected axis scaled by dynamic extent.
        try:
            pivot_2d = self._project_point(context, self.pivot)
            axis_vec = self._axis_world(axis).normalized()
            extent = self._dynamic_plane_extent(context)
            end_2d = self._project_point(context, self.pivot + axis_vec * extent)
            if pivot_2d is not None and end_2d is not None:
                axis_2d = end_2d - pivot_2d
                if axis_2d.length > 1e-6:
                    axis_2d.normalize()
                    mouse_2d = Vector((float(getattr(event, "mouse_region_x", 0.0)), float(getattr(event, "mouse_region_y", 0.0))))
                    screen_delta = (mouse_2d - pivot_2d).dot(axis_2d)
                    scale = extent / max((end_2d - pivot_2d).length, 1e-6)
                    return screen_delta * scale
        except Exception:
            pass
        return 0.0

    def _start_plane_drag(self, context, event):
        self._update_hover_axis(context, event)
        axis = self.locked_axis or self.hover_axis or "X"
        self.dragging_plane = True
        self.drag_axis = axis
        self.drag_offset = 0.0
        self._drag_start_offset = 0.0
        self._drag_start_axis_param = self._mouse_axis_param(context, event, axis)
        self._last_mouse = (getattr(event, "mouse_region_x", 0), getattr(event, "mouse_region_y", 0))
        self._update_status(context)
        log_event("flip_tool", "drag_start", {
            "axis": axis,
            "axis_label": AXIS_INFO.get(axis, AXIS_INFO["X"])["label"],
            "axis_param": self._drag_start_axis_param,
            "pivot": list(self.pivot),
        })
        self._redraw(context)

    def _update_plane_drag(self, context, event):
        axis = self.drag_axis or self.hover_axis or "X"
        current = self._mouse_axis_param(context, event, axis)
        self.drag_offset = float(getattr(self, "_drag_start_offset", 0.0) or 0.0) + (current - float(getattr(self, "_drag_start_axis_param", 0.0) or 0.0))
        self.hover_axis = axis
        self._last_mouse = (getattr(event, "mouse_region_x", 0), getattr(event, "mouse_region_y", 0))
        self._update_status(context)
        self._redraw(context)

    def _finish_plane_drag(self, context, event):
        if getattr(self, "dragging_plane", False):
            self._update_plane_drag(context, event)
        axis = self.drag_axis or self.locked_axis or self.hover_axis or "X"
        ok = self._execute_flip(context, axis=axis)
        log_event("flip_tool", "drag_finish", {
            "axis": axis,
            "drag_offset": float(getattr(self, "drag_offset", 0.0) or 0.0),
            "ok": bool(ok),
        })
        return ok

    def _toggle_copy(self, context):
        self.copy_mode = not self.copy_mode
        self._update_status(context)
        log_event("flip_tool", "copy_mode_toggle", {"copy_mode": self.copy_mode})

    def _toggle_coord_mode(self, context):
        self.coord_mode = "LOCAL" if self.coord_mode == "WORLD" else "WORLD"
        self._update_status(context)
        log_event("flip_tool", "coord_mode_toggle", {"coord_mode": self.coord_mode})

    def _update_status(self, context):
        axis = self.drag_axis if getattr(self, "dragging_plane", False) else self.hover_axis
        axis_label = AXIS_INFO.get(axis, AXIS_INFO["X"])["label"]
        mode = "复制翻转" if self.copy_mode else "翻转"
        coord = "世界轴" if self.coord_mode == "WORLD" else "对象本地轴"
        drag_text = ""
        if getattr(self, "dragging_plane", False):
            drag_text = f" | 拖动距离 {float(getattr(self, 'drag_offset', 0.0) or 0.0):.3f}"
        try:
            context.workspace.status_text_set(
                f"{mode}：拖动/释放 {axis_label} 翻转面定位镜像面{drag_text} | X/Y/Z或方向键锁轴 | Ctrl复制 | Alt切换{coord}"
            )
        except Exception:
            pass

    def _execute_flip(self, context, axis=None):
        axis = axis or self.locked_axis or self.hover_axis or "X"
        normal = self._axis_world(axis)
        mirror_pivot = self._mirror_plane_center(axis)
        result = reflect_objects(context, self.objects, mirror_pivot, normal, copy=self.copy_mode)
        if result:
            axis_label = AXIS_INFO.get(axis, AXIS_INFO["X"])["label"]
            log_event("flip_tool", "execute", {
                "axis": axis,
                "axis_label": axis_label,
                "copy_mode": self.copy_mode,
                "coord_mode": self.coord_mode,
                "pivot": list(mirror_pivot),
                "original_pivot": list(self.pivot),
                "drag_offset": float(getattr(self, "drag_offset", 0.0) or 0.0),
                "result_objects": [getattr(o, "name", "") for o in result],
            })
            self.report({'INFO'}, f"已按 {axis_label} {'复制' if self.copy_mode else ''}翻转")
            return True
        self.report({'WARNING'}, "翻转失败")
        return False

    def on_modal(self, context, event):
        # Some Blender builds do not send LEFT_CTRL reliably to modal tools; keep
        # edge detection using event.ctrl as a fallback.
        ctrl_now = bool(getattr(event, "ctrl", False))
        if event.value == 'PRESS' and event.type in CTRL_KEYS:
            self._toggle_copy(context)
            self._ctrl_down = True
            self._redraw(context)
            return {'RUNNING_MODAL'}
        if ctrl_now and not getattr(self, "_ctrl_down", False):
            self._toggle_copy(context)
            self._ctrl_down = True
            self._redraw(context)
            return {'RUNNING_MODAL'}
        if not ctrl_now:
            self._ctrl_down = False

        if event.value == 'PRESS' and event.type in ALT_KEYS:
            self._toggle_coord_mode(context)
            self._redraw(context)
            return {'RUNNING_MODAL'}

        if event.value == 'PRESS' and event.type in {'X', 'Y', 'Z'}:
            self.locked_axis = None if self.locked_axis == event.type else event.type
            self.hover_axis = self.locked_axis or self.hover_axis
            self._update_status(context)
            self._redraw(context)
            return {'RUNNING_MODAL'}

        if event.value == 'PRESS' and event.type in {'RIGHT_ARROW', 'LEFT_ARROW', 'UP_ARROW'}:
            mapping = {'RIGHT_ARROW': 'X', 'LEFT_ARROW': 'Y', 'UP_ARROW': 'Z'}
            self.locked_axis = mapping[event.type]
            self.hover_axis = self.locked_axis
            self._update_status(context)
            self._redraw(context)
            return {'RUNNING_MODAL'}

        if getattr(self, "dragging_plane", False):
            if event.type in {'MOUSEMOVE', 'INBETWEEN_MOUSEMOVE'}:
                self._update_plane_drag(context, event)
                return {'RUNNING_MODAL'}
            if event.type == 'LEFTMOUSE' and event.value == 'RELEASE':
                self._finish_plane_drag(context, event)
                try:
                    self.safe_cleanup(context)
                    context.window_manager["su_active_tool_instance"] = ""
                    context.window_manager["su_active_tool"] = ""
                except Exception:
                    pass
                return {'FINISHED'}

        if event.type in {'MOUSEMOVE', 'INBETWEEN_MOUSEMOVE'}:
            self._update_hover_axis(context, event)
            self._update_status(context)
            self._redraw(context)
            return {'RUNNING_MODAL'}

        return {'RUNNING_MODAL'}

    def on_confirm(self, context, event):
        # BaseTool routes LEFTMOUSE PRESS here.  SU-style Flip should not execute
        # immediately on press; pressing a colored plane starts a drag so the
        # user can move the mirror plane along its axis and release to confirm.
        if event.type == 'LEFTMOUSE':
            self._start_plane_drag(context, event)
            return False
        # Enter confirms the currently highlighted plane at the current offset.
        self._execute_flip(context)
        return True

    def _draw_plane(self, context, axis):
        info = AXIS_INFO.get(axis, AXIS_INFO["X"])
        quad = self._plane_quad(context, axis)
        active = axis == self.hover_axis
        fill = info["fill"]
        edge = info["color"]
        if active:
            fill = (fill[0], fill[1], fill[2], min(fill[3] + 0.08, 0.21))
            edge_width = 4.0
        else:
            edge_width = 1.8
        # Draw translucent plane first, then outline and center cross line.
        try:
            self.renderer.draw_filled_quad(quad, color=fill)
        except Exception:
            pass
        self.renderer.draw_2d_lines(quad, color=edge, line_width=edge_width)

        # Subtle line through the center in the plane's normal color.
        u, _v = self._basis_for_plane(axis)
        extent = self._dynamic_plane_extent(context)
        self.renderer.draw_2d_lines(
            [self.pivot - u * extent, self.pivot + u * extent],
            color=edge,
            line_width=2.0 if active else 1.0,
        )

    def draw_overlay_3d(self, context):
        if not hasattr(self, "renderer"):
            return
        # Draw inactive planes first; active last so it visually sits on top.
        for axis in ("X", "Y", "Z"):
            if axis != self.hover_axis:
                self._draw_plane(context, axis)
        self._draw_plane(context, self.hover_axis)

        # If a plane is being dragged, draw a yellow guide from the original
        # selection center to the current mirror plane center.
        if getattr(self, "dragging_plane", False) and abs(float(getattr(self, "drag_offset", 0.0) or 0.0)) > 1e-6:
            axis = self.drag_axis or self.hover_axis or "X"
            c = self._mirror_plane_center(axis)
            self.renderer.draw_2d_lines([self.pivot, c], color=(1.0, 0.9, 0.0, 1.0), line_width=3.0)

        # Yellow pivot marker.
        size = max(self.object_radius * 0.045, self._dynamic_plane_extent(context) * 0.025)
        self.renderer.draw_2d_lines([self.pivot + Vector((-size, 0, 0)), self.pivot + Vector((size, 0, 0))], color=(1, 1, 0, 1), line_width=3)
        self.renderer.draw_2d_lines([self.pivot + Vector((0, -size, 0)), self.pivot + Vector((0, size, 0))], color=(1, 1, 0, 1), line_width=3)
        self.renderer.draw_2d_lines([self.pivot + Vector((0, 0, -size)), self.pivot + Vector((0, 0, size))], color=(1, 1, 0, 1), line_width=3)

    def draw_overlay_2d(self, context):
        if not hasattr(self, "renderer"):
            return
        info = AXIS_INFO.get(self.hover_axis, AXIS_INFO["X"])
        coord = "世界轴" if self.coord_mode == "WORLD" else "对象本地轴"
        text = f"镜像/翻转 | 当前：{info['plane_label']} | 坐标：{coord}"
        if self.copy_mode:
            text += " | + 复制模式"
        if self.locked_axis:
            text += f" | 已锁定 {self.locked_axis}"
        if getattr(self, "dragging_plane", False):
            text += f" | 拖动距离 {float(getattr(self, 'drag_offset', 0.0) or 0.0):.3f}"
        if getattr(self, "dragging", False):
            try:
                draw_measurement_hud(self.renderer, "镜像拖动", f"{float(getattr(self, 'drag_offset', 0.0) or 0.0):.3f}m", text, value_color=HUD_DISTANCE_COLOR)
            except Exception:
                draw_hud(self.renderer, text)
        else:
            draw_hud(self.renderer, text)
        draw_hint(self.renderer, "按住/拖动彩色平面定位镜像面，松开确认；Ctrl 复制；Alt 世界/本地轴")
        if self.copy_mode:
            mx, my = getattr(self, "_last_mouse", (40, 90))
            draw_mouse_hint(self.renderer, "+", mouse_x=int(mx), mouse_y=int(my), y_offset=18, font_size=32, color=(0.0, 1.0, 1.0, 1.0))


def register():
    bpy.utils.register_class(SUFlipTool)


def unregister():
    bpy.utils.unregister_class(SUFlipTool)
