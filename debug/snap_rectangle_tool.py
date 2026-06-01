
# su_modeling_mode/tools/snap_rectangle_tool.py
# -*- coding: utf-8 -*-
"""
SU Snap Rectangle Tool V2 - SU Logic Compatible

V24 更新：
- 建模逻辑对齐正式矩形工具；
- 吸附只作为增强，不改变矩形工具核心流程；
- 新增键盘输入宽度,高度；
- 支持 4,3 或 4,3m 或 4000,3000mm 这类输入；
- 第一角点 / 对角点均支持统一吸附；
- 命中已有 Mesh 面时使用该面平面；
- 点击空白时使用世界 XY 平面；
- 创建独立 Mesh 矩形面；
- 创建后 Origin 自动居中。

交互：
1. 点击第一角点；
2. 鼠标拖拽对角点，或输入 宽度,高度 后 Enter；
3. 点击 / Enter 创建；
4. Backspace 删除输入或取消当前矩形；
5. 矩形完成后工具保持激活，可继续画下一个。
"""

import bpy
from mathutils import Vector
from bpy_extras.view3d_utils import (
    region_2d_to_origin_3d,
    region_2d_to_vector_3d,
)

from .base_tool import SUBaseTool
from ..core.overlay_renderer import GhostRenderer
from ..core.snap_engine import make_default_snap_engine


MIN_SIZE = 0.0005


class SUSnapRectangleTool(SUBaseTool):
    bl_idname = "su_mode.snap_rectangle_tool"
    bl_label = "SU Snap Rectangle Tool"

    def on_invoke(self, context, event):
        self.renderer = GhostRenderer()
        self.snap_engine = make_default_snap_engine(context, pixel_radius=30.0)

        self.stage = 0
        self.first_point = None
        self.second_point = None
        self.preview_points = []
        self.current_snap = None

        self.input_text = ""

        self.plane_origin = None
        self.plane_n = Vector((0, 0, 1))
        self.plane_u = Vector((1, 0, 0))
        self.plane_v = Vector((0, 1, 0))

        context.workspace.status_text_set("吸附矩形 V2：点击第一角点")
        self._redraw(context)
        print("[SU SnapRectangle] V2 invoked")
        return True

    # ------------------------------------------------------------------
    # Basic helpers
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

    def _ray_from_mouse(self, context, event):
        mouse = (event.mouse_region_x, event.mouse_region_y)
        ro = region_2d_to_origin_3d(context.region, context.region_data, mouse)
        rd = region_2d_to_vector_3d(context.region, context.region_data, mouse).normalized()
        return ro, rd

    def _ray_cast_scene(self, context, event):
        ro, rd = self._ray_from_mouse(context, event)
        depsgraph = context.evaluated_depsgraph_get()

        try:
            hit, loc, normal, index, obj, matrix = context.scene.ray_cast(depsgraph, ro, rd)
        except Exception:
            return None, None, None, -1

        if hit:
            if obj and obj.type == "MESH" and index >= 0:
                try:
                    n = (obj.matrix_world.to_3x3() @ obj.data.polygons[index].normal).normalized()
                    return obj, loc.copy(), n, index
                except Exception:
                    pass
            return obj, loc.copy(), normal.normalized(), index

        return None, None, None, -1

    def _intersect_world_xy(self, context, event):
        ro, rd = self._ray_from_mouse(context, event)
        den = rd.z
        if abs(den) < 1e-9:
            return ro + rd * 10.0
        return ro + rd * (-ro.z / den)

    def _make_basis_from_normal(self, normal):
        n = normal.normalized() if normal and normal.length > 1e-9 else Vector((0, 0, 1))

        ref = Vector((1, 0, 0))
        if abs(ref.dot(n)) > 0.95:
            ref = Vector((0, 1, 0))

        u = ref - n * ref.dot(n)
        if u.length < 1e-9:
            u = Vector((1, 0, 0))
        u.normalize()

        v = n.cross(u).normalized()
        return u, v, n

    def _project_to_plane(self, p):
        if self.plane_origin is None:
            return p
        d = (p - self.plane_origin).dot(self.plane_n)
        return p - self.plane_n * d

    def _project_mouse_to_plane(self, context, event):
        if self.plane_origin is None:
            return self._intersect_world_xy(context, event)

        ro, rd = self._ray_from_mouse(context, event)
        den = rd.dot(self.plane_n)

        if abs(den) < 1e-9:
            return self.plane_origin.copy()

        t = (self.plane_origin - ro).dot(self.plane_n) / den
        return ro + rd * t

    def _mouse_point(self, context, event, project_to_plane=False):
        mouse_xy = (event.mouse_region_x, event.mouse_region_y)
        self.current_snap = self.snap_engine.find_nearest(context, mouse_xy)

        if self.current_snap:
            p = self.current_snap.world.copy()
            return self._project_to_plane(p) if project_to_plane else p

        if project_to_plane:
            return self._project_mouse_to_plane(context, event)

        obj, loc, normal, index = self._ray_cast_scene(context, event)
        if loc is not None:
            return loc.copy()

        return self._intersect_world_xy(context, event)

    # ------------------------------------------------------------------
    # Numeric input
    # ------------------------------------------------------------------

    def _event_char(self, event):
        digit_map = {
            "ZERO": "0", "ONE": "1", "TWO": "2", "THREE": "3", "FOUR": "4",
            "FIVE": "5", "SIX": "6", "SEVEN": "7", "EIGHT": "8", "NINE": "9",
            "NUMPAD_0": "0", "NUMPAD_1": "1", "NUMPAD_2": "2", "NUMPAD_3": "3",
            "NUMPAD_4": "4", "NUMPAD_5": "5", "NUMPAD_6": "6", "NUMPAD_7": "7",
            "NUMPAD_8": "8", "NUMPAD_9": "9",
        }

        if event.type in digit_map:
            return digit_map[event.type]

        if event.type in {"PERIOD", "NUMPAD_PERIOD"}:
            return "."

        if event.type in {"COMMA"}:
            return ","

        if event.type in {"MINUS", "NUMPAD_MINUS"}:
            return "-"

        if event.type == "M":
            return "m"

        return None

    def _parse_length(self, token):
        token = token.strip().lower()
        if not token or token in {"-", ".", "-."}:
            return None

        try:
            if token.endswith("mm"):
                return float(token[:-2]) / 1000.0
            if token.endswith("cm"):
                return float(token[:-2]) / 100.0
            if token.endswith("m"):
                return float(token[:-1])

            # 默认按米，和 Blender 单位一致。
            return float(token)
        except Exception:
            return None

    def _parse_size_input(self):
        text = self.input_text.strip()
        if not text:
            return None

        if "," in text:
            parts = text.split(",", 1)
        elif "x" in text.lower():
            parts = text.lower().split("x", 1)
        else:
            return None

        w = self._parse_length(parts[0])
        h = self._parse_length(parts[1])

        if w is None or h is None:
            return None

        return w, h

    # ------------------------------------------------------------------
    # Rectangle
    # ------------------------------------------------------------------

    def _set_plane_from_first_click(self, context, event, first_point):
        obj, loc, normal, index = self._ray_cast_scene(context, event)

        if loc is not None and normal is not None:
            self.plane_origin = first_point.copy()
            self.plane_u, self.plane_v, self.plane_n = self._make_basis_from_normal(normal)
            return

        self.plane_origin = first_point.copy()
        self.plane_u = Vector((1, 0, 0))
        self.plane_v = Vector((0, 1, 0))
        self.plane_n = Vector((0, 0, 1))

    def _rect_points_from_size(self, width, height):
        p0 = self.first_point
        p1 = p0 + self.plane_u * width
        p2 = p0 + self.plane_u * width + self.plane_v * height
        p3 = p0 + self.plane_v * height
        return [p0, p1, p2, p3]

    def _rect_points_from_diagonal(self, p1, p2):
        d = p2 - p1
        u_len = d.dot(self.plane_u)
        v_len = d.dot(self.plane_v)
        return self._rect_points_from_size(u_len, v_len)

    def _update_preview_from_mouse(self, context, event):
        if self.stage != 1 or self.first_point is None:
            return False

        if self.input_text:
            return self._update_preview_from_input()

        p = self._mouse_point(context, event, project_to_plane=True)
        self.second_point = p.copy()
        self.preview_points = self._rect_points_from_diagonal(self.first_point, self.second_point)
        return True

    def _update_preview_from_input(self):
        parsed = self._parse_size_input()
        if parsed is None or self.first_point is None:
            return False

        w, h = parsed
        self.preview_points = self._rect_points_from_size(w, h)
        self.second_point = self.preview_points[2].copy()
        return True

    def _preview_valid(self):
        if len(self.preview_points) != 4:
            return False

        a = (self.preview_points[1] - self.preview_points[0]).length
        b = (self.preview_points[3] - self.preview_points[0]).length
        return a >= MIN_SIZE and b >= MIN_SIZE

    def _center_origin(self, obj):
        if not obj or obj.type != "MESH" or not obj.data.vertices:
            return False

        old_mw = obj.matrix_world.copy()
        pts = [old_mw @ v.co for v in obj.data.vertices]

        min_v = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
        max_v = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
        center_world = (min_v + max_v) * 0.5

        new_mw = old_mw.copy()
        new_mw.translation = center_world
        inv_new = new_mw.inverted()

        try:
            for v in obj.data.vertices:
                v.co = inv_new @ (old_mw @ v.co)
            obj.matrix_world = new_mw
            obj.data.update()
            return True
        except Exception as e:
            print(f"[SU SnapRectangle V2] center origin failed: {e}")
            return False

    def _create_rectangle(self, context):
        if not self._preview_valid():
            context.workspace.status_text_set("吸附矩形 V2：矩形尺寸太小")
            return None

        mesh = bpy.data.meshes.new("SU_Snap_Rectangle_Mesh")
        obj = bpy.data.objects.new("SU_Snap_Rectangle", mesh)
        context.collection.objects.link(obj)

        mesh.from_pydata([tuple(p) for p in self.preview_points], [], [(0, 1, 2, 3)])
        mesh.update()

        self._center_origin(obj)

        try:
            bpy.ops.object.select_all(action='DESELECT')
            obj.select_set(True)
            context.view_layer.objects.active = obj
            bpy.ops.ed.undo_push(message="SU Snap Rectangle V2")
        except Exception:
            pass

        return obj

    # ------------------------------------------------------------------
    # Workflow
    # ------------------------------------------------------------------

    def _begin_first_point(self, context, event):
        p = self._mouse_point(context, event, project_to_plane=False)
        self.first_point = p.copy()
        self.second_point = None
        self.preview_points = []
        self.input_text = ""

        self._set_plane_from_first_click(context, event, self.first_point)

        self.stage = 1
        context.workspace.status_text_set("吸附矩形 V2：点击对角点，或输入 宽度,高度 后 Enter")
        return True

    def _finish_rectangle(self, context, event=None):
        if self.input_text:
            self._update_preview_from_input()
        elif event is not None:
            self._update_preview_from_mouse(context, event)

        obj = self._create_rectangle(context)

        self.stage = 0
        self.first_point = None
        self.second_point = None
        self.preview_points = []
        self.input_text = ""
        self.current_snap = None
        self.plane_origin = None

        context.workspace.status_text_set("吸附矩形 V2：点击第一角点")
        return obj is not None

    def _cancel_current(self, context):
        self.stage = 0
        self.first_point = None
        self.second_point = None
        self.preview_points = []
        self.input_text = ""
        self.current_snap = None
        self.plane_origin = None
        context.workspace.status_text_set("吸附矩形 V2：已取消，点击第一角点")

    # ------------------------------------------------------------------
    # Modal
    # ------------------------------------------------------------------

    def on_modal(self, context, event):
        if event.value == "PRESS":
            ch = self._event_char(event)

            if ch is not None and self.stage == 1:
                self.input_text += ch
                self._update_preview_from_input()
                context.workspace.status_text_set(f"吸附矩形 V2：尺寸输入 {self.input_text} | Enter创建")
                self._redraw(context)
                return {'RUNNING_MODAL'}

            if event.type in {"RET", "NUMPAD_ENTER"}:
                if self.stage == 1:
                    self._finish_rectangle(context, event=None)
                self._redraw(context)
                return {'RUNNING_MODAL'}

            if event.type == "BACK_SPACE":
                if self.input_text:
                    self.input_text = self.input_text[:-1]
                    self._update_preview_from_input()
                    context.workspace.status_text_set(f"吸附矩形 V2：尺寸输入 {self.input_text}")
                else:
                    self._cancel_current(context)
                self._redraw(context)
                return {'RUNNING_MODAL'}

        if event.type == "MOUSEMOVE":
            if self.stage == 0:
                self._mouse_point(context, event, project_to_plane=False)
            else:
                self._update_preview_from_mouse(context, event)

            self._redraw(context)
            return {'RUNNING_MODAL'}

        return {'RUNNING_MODAL'}

    def on_confirm(self, context, event):
        if self.stage == 0:
            self._begin_first_point(context, event)
        else:
            self._finish_rectangle(context, event)
        self._redraw(context)
        return False

    # ------------------------------------------------------------------
    # Draw
    # ------------------------------------------------------------------

    def _draw_cross(self, p, size=0.07, color=(0.2, 1.0, 0.2, 1.0), width=3.0):
        self.renderer.draw_2d_lines([p + Vector((-size, 0, 0)), p + Vector((size, 0, 0))], color=color, line_width=width)
        self.renderer.draw_2d_lines([p + Vector((0, -size, 0)), p + Vector((0, size, 0))], color=color, line_width=width)
        self.renderer.draw_2d_lines([p + Vector((0, 0, -size)), p + Vector((0, 0, size))], color=color, line_width=width)

    def draw_overlay_3d(self, context):
        if not hasattr(self, "renderer"):
            return

        if self.first_point is not None:
            self._draw_cross(self.first_point, size=0.06, color=(1.0, 0.85, 0.1, 1.0), width=3.0)

        if len(self.preview_points) == 4:
            pts = self.preview_points + [self.preview_points[0]]
            self.renderer.draw_2d_lines(pts, color=(0.15, 1.0, 1.0, 1.0), line_width=3.5)

        if self.current_snap:
            p = self.current_snap.world.copy()
            if self.stage == 1 and self.plane_origin is not None:
                p = self._project_to_plane(p)
            self._draw_cross(p, size=0.08, color=(0.2, 1.0, 0.2, 1.0), width=4.0)

    def draw_overlay_2d(self, context):
        if not hasattr(self, "renderer"):
            return

        if self.stage == 0:
            text = "吸附矩形 V2 | 点击第一角点"
        else:
            if self.input_text:
                text = f"吸附矩形 V2 | 尺寸输入：{self.input_text} | Enter创建"
            else:
                text = "吸附矩形 V2 | 点击对角点，或输入 宽度,高度"

        if self.current_snap:
            text += f" | {self.current_snap.display_label()}"

        self.renderer.draw_text(text, x=40, y=40, font_size=22, color=(1.0, 1.0, 0.0, 1.0))


def register():
    bpy.utils.register_class(SUSnapRectangleTool)


def unregister():
    bpy.utils.unregister_class(SUSnapRectangleTool)
