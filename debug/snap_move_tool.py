
# su_modeling_mode/tools/snap_move_tool.py
# -*- coding: utf-8 -*-
"""
SU Snap Move Tool V2 - SU Logic Compatible

V24 更新：
- 基点 → 目标点逻辑保持；
- 支持 X/Y/Z 锁轴；
- 按住 Shift 临时取消锁轴；
- 吸附点作为基点和目标点；
- 多对象移动；
- Backspace 取消当前移动并恢复原位。
"""

import bpy
from mathutils import Vector
from bpy_extras.view3d_utils import region_2d_to_origin_3d, region_2d_to_vector_3d

from .base_tool import SUBaseTool
from ..core.overlay_renderer import GhostRenderer
from ..core.snap_engine import make_default_snap_engine


class SUSnapMoveTool(SUBaseTool):
    bl_idname = "su_mode.snap_move_tool"
    bl_label = "SU Snap Move Tool"

    def on_invoke(self, context, event):
        self.renderer = GhostRenderer()
        self.snap_engine = make_default_snap_engine(context, pixel_radius=32.0)

        self.objects = [obj for obj in context.selected_objects if obj]
        if not self.objects:
            self.report({'WARNING'}, "请先选择要移动的对象")
            return False

        self.stage = 0
        self.base = None
        self.target = None
        self.delta = Vector((0, 0, 0))
        self.original_mats = {obj.name: obj.matrix_world.copy() for obj in self.objects}
        self.current_snap = None
        self.axis_lock = None
        self.shift_down = False

        context.workspace.status_text_set("吸附移动 V2：点击移动基点")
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

    def _apply_axis_lock(self, delta):
        if self.shift_down:
            return delta

        if self.axis_lock == "X":
            return Vector((delta.x, 0, 0))
        if self.axis_lock == "Y":
            return Vector((0, delta.y, 0))
        if self.axis_lock == "Z":
            return Vector((0, 0, delta.z))
        return delta

    def _preview_move(self, context, event):
        if self.stage != 1 or self.base is None:
            return

        p = self._mouse_point(context, event)
        self.delta = self._apply_axis_lock(p - self.base)
        self.target = self.base + self.delta

        for obj in self.objects:
            old = self.original_mats.get(obj.name)
            if old:
                m = old.copy()
                m.translation = old.translation + self.delta
                obj.matrix_world = m

    def _cancel_preview(self, context):
        for obj in self.objects:
            old = self.original_mats.get(obj.name)
            if old:
                obj.matrix_world = old.copy()

        self.stage = 0
        self.base = None
        self.target = None
        self.delta = Vector((0, 0, 0))
        self.axis_lock = None
        context.workspace.status_text_set("吸附移动 V2：已取消，点击移动基点")

    def _commit_move(self, context):
        try:
            bpy.ops.ed.undo_push(message="SU Snap Move V2")
        except Exception:
            pass

        self.stage = 0
        self.original_mats = {obj.name: obj.matrix_world.copy() for obj in self.objects}
        self.base = None
        self.target = None
        self.delta = Vector((0, 0, 0))
        context.workspace.status_text_set("吸附移动 V2：完成，点击新的移动基点")

    def on_modal(self, context, event):
        self.shift_down = bool(getattr(event, "shift", False))

        if event.value == "PRESS" and event.type in {"X", "Y", "Z"}:
            self.axis_lock = None if self.axis_lock == event.type else event.type
            self._redraw(context)
            return {'RUNNING_MODAL'}

        if event.value == "PRESS" and event.type == "BACK_SPACE":
            self._cancel_preview(context)
            self._redraw(context)
            return {'RUNNING_MODAL'}

        if event.value == "PRESS" and event.type in {"RET", "NUMPAD_ENTER"}:
            if self.stage == 1:
                self._commit_move(context)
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
        if self.stage == 0:
            self.base = self._mouse_point(context, event)
            self.target = self.base.copy()
            self.stage = 1
            context.workspace.status_text_set("吸附移动 V2：点击目标点 | X/Y/Z 锁轴 | Shift 临时取消锁轴")
        else:
            self._preview_move(context, event)
            self._commit_move(context)

        self._redraw(context)
        return False

    def _draw_cross(self, p, size=0.08, color=(0.2, 1.0, 0.2, 1.0), width=3.0):
        self.renderer.draw_2d_lines([p + Vector((-size, 0, 0)), p + Vector((size, 0, 0))], color=color, line_width=width)
        self.renderer.draw_2d_lines([p + Vector((0, -size, 0)), p + Vector((0, size, 0))], color=color, line_width=width)
        self.renderer.draw_2d_lines([p + Vector((0, 0, -size)), p + Vector((0, 0, size))], color=color, line_width=width)

    def draw_overlay_3d(self, context):
        if not hasattr(self, "renderer"):
            return

        if self.base is not None:
            self._draw_cross(self.base, color=(1.0, 0.85, 0.1, 1.0))

        if self.target is not None:
            self._draw_cross(self.target, color=(0.2, 1.0, 0.2, 1.0), width=4.0)
            self.renderer.draw_2d_lines([self.base, self.target], color=(0.15, 1.0, 1.0, 1.0), line_width=3.0)
        elif self.current_snap:
            self._draw_cross(self.current_snap.world, color=(0.2, 1.0, 0.2, 1.0), width=4.0)

    def draw_overlay_2d(self, context):
        if not hasattr(self, "renderer"):
            return

        text = "吸附移动 V2 | "
        text += "点击基点" if self.stage == 0 else "点击目标点 / X Y Z锁轴 / Shift临时自由"
        if self.axis_lock and not self.shift_down:
            text += f" | 锁轴 {self.axis_lock}"
        if self.shift_down:
            text += " | Shift自由"
        if self.current_snap:
            text += f" | {self.current_snap.display_label()}"

        self.renderer.draw_text(text, x=40, y=40, font_size=22, color=(1.0, 1.0, 0.0, 1.0))


def register():
    bpy.utils.register_class(SUSnapMoveTool)


def unregister():
    bpy.utils.unregister_class(SUSnapMoveTool)
