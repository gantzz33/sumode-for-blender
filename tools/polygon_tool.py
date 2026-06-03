
# su_modeling_mode/tools/polygon_tool.py
# -*- coding: utf-8 -*-
"""
SU Polygon Tool

将多边形工具改成与 Circle Tool 当前版 一致的 SU 输入逻辑。

正确流程：
A. 自定义边数：
   1. 点击多边形工具；
   2. HUD 立即显示：多边形工具 | 边数输入: 6；
   3. 输入 8；
   4. Enter；
   5. 点击中心点；
   6. 输入半径 1000；
   7. Enter；
   8. 创建 8 边、外接半径 1000 的多边形面。

B. 默认边数：
   1. 点击多边形工具；
   2. HUD 显示：边数输入: 6；
   3. 不输入，直接点击中心；
   4. 输入半径或鼠标拖拽；
   5. Enter / 点击创建；
   6. 使用默认 6 边。

额外兼容：
- 如果输入边数后忘记 Enter，直接点击中心，也会先应用边数；
- 半径阶段输入数字时实时预览；
- Backspace 可删除输入；
- 小数点支持半径输入；
- +/- 仍可调整边数；
- 点击已有面时，多边形落在该面平面；
- 点击空白处时，多边形落在世界 XY 平面；
- 命中 Object Mode 下的 Mesh 时，优先写入该对象；
- 否则创建独立 Mesh 对象。
"""

import math
from ..core.hud import draw_measurement_hud, HUD_DISTANCE_COLOR
import bpy
import bmesh
from mathutils import Vector
try:
    from ..preferences import parse_length_value, format_length_value
except Exception:
    parse_length_value = None
    format_length_value = None
from bpy_extras.view3d_utils import (
    region_2d_to_origin_3d,
    region_2d_to_vector_3d,
)

from .base_tool import SUBaseTool
from ..core.overlay_renderer import GhostRenderer


MIN_RADIUS = 0.0005
DEFAULT_RADIUS = 1.0
DEFAULT_SIDES = 6
MIN_SIDES = 3
MAX_SIDES = 360


DIGIT_KEYS = {
    "ZERO": "0",
    "ONE": "1",
    "TWO": "2",
    "THREE": "3",
    "FOUR": "4",
    "FIVE": "5",
    "SIX": "6",
    "SEVEN": "7",
    "EIGHT": "8",
    "NINE": "9",
    "NUMPAD_0": "0",
    "NUMPAD_1": "1",
    "NUMPAD_2": "2",
    "NUMPAD_3": "3",
    "NUMPAD_4": "4",
    "NUMPAD_5": "5",
    "NUMPAD_6": "6",
    "NUMPAD_7": "7",
    "NUMPAD_8": "8",
    "NUMPAD_9": "9",
}

DECIMAL_KEYS = {"PERIOD", "NUMPAD_PERIOD", "COMMA"}


class SUPolygonTool(SUBaseTool):
    bl_idname = "su_mode.polygon_tool"
    bl_label = "SU Polygon Tool"

    def reset_tool(self, context, keep_sides=True):
        self.stage = 0

        self.center = None
        self.radius = DEFAULT_RADIUS

        if not keep_sides or not hasattr(self, "sides"):
            self.sides = DEFAULT_SIDES

        self.plane_origin = None
        self.plane_u = Vector((1, 0, 0))
        self.plane_v = Vector((0, 1, 0))
        self.plane_n = Vector((0, 0, 1))

        self.target_obj = None
        self.hit_location = None
        self.hit_normal = None

        self.preview_points = []

        # 当前版 自己管理输入，不依赖 NumericInput。
        self.side_buffer = ""
        self.radius_buffer = ""

        context.workspace.status_text_set(
            f"多边形工具：边数输入 {self.sides} | 输入新边数或直接点击中心"
        )

        self._force_redraw(context)

    def on_invoke(self, context, event):
        self.renderer = GhostRenderer()
        self.sides = DEFAULT_SIDES
        self.reset_tool(context, keep_sides=True)

        self._force_redraw(context)
        self._schedule_delayed_redraw()

        print("[SU Polygon] invoked, waiting for side input")
        return True

    # ------------------------------------------------------------------
    # Redraw helpers
    # ------------------------------------------------------------------

    def _force_redraw(self, context):
        try:
            if context.area:
                context.area.tag_redraw()
        except Exception:
            pass

        try:
            for area in context.screen.areas:
                if area.type == "VIEW_3D":
                    area.tag_redraw()
        except Exception:
            pass

    def _schedule_delayed_redraw(self):
        def _redraw_once():
            try:
                wm = bpy.context.window_manager
                for window in wm.windows:
                    screen = window.screen
                    for area in screen.areas:
                        if area.type == "VIEW_3D":
                            area.tag_redraw()
            except Exception:
                pass
            return None

        try:
            bpy.app.timers.register(_redraw_once, first_interval=0.05)
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Input helpers
    # ------------------------------------------------------------------

    def _event_digit(self, event):
        if event.value != "PRESS":
            return None
        return DIGIT_KEYS.get(event.type)

    def _event_decimal(self, event):
        if event.value != "PRESS":
            return False
        return event.type in DECIMAL_KEYS

    def _event_backspace(self, event):
        return event.value == "PRESS" and event.type == "BACK_SPACE"

    def _event_enter(self, event):
        return event.value == "PRESS" and event.type in {"RET", "NUMPAD_ENTER"}

    def _side_display_value(self):
        if self.side_buffer:
            return self.side_buffer
        return str(self.sides)

    def _update_side_status(self, context):
        context.workspace.status_text_set(
            f"多边形工具：边数输入 {self._side_display_value()} | Enter确认 | 点击中心也会应用"
        )

    def _update_radius_status(self, context):
        text = f"多边形工具：半径输入 | 边数 {self.sides}"
        if self.radius_buffer:
            text += f" | 半径 {self.radius_buffer}"
        else:
            text += " | 输入半径或拖拽"
        context.workspace.status_text_set(text)

    def _handle_side_input(self, context, event):
        """
        stage 0：边数输入。
        返回 True 表示事件已被本工具吃掉。
        """
        digit = self._event_digit(event)
        if digit is not None:
            if len(self.side_buffer) < 3:
                self.side_buffer += digit
            self._update_side_status(context)
            self._force_redraw(context)
            return True

        if self._event_backspace(event):
            self.side_buffer = self.side_buffer[:-1]
            self._update_side_status(context)
            self._force_redraw(context)
            return True

        if self._event_enter(event):
            if self.side_buffer:
                self._apply_sides_from_buffer()
            context.workspace.status_text_set(
                f"多边形工具：边数输入 {self.sides} 已确认 | 点击确定中心"
            )
            self._force_redraw(context)
            return True

        return False

    def _handle_radius_input(self, context, event):
        """
        stage 1：半径输入。
        返回 True 表示事件已被本工具吃掉。
        """
        digit = self._event_digit(event)
        if digit is not None:
            if len(self.radius_buffer) < 12:
                self.radius_buffer += digit
                self._update_preview_from_radius_buffer()
            self._update_radius_status(context)
            self._force_redraw(context)
            return True

        if self._event_decimal(event):
            if "." not in self.radius_buffer:
                if not self.radius_buffer:
                    self.radius_buffer = "0"
                self.radius_buffer += "."
            self._update_radius_status(context)
            self._force_redraw(context)
            return True

        if self._event_backspace(event):
            self.radius_buffer = self.radius_buffer[:-1]
            self._update_preview_from_radius_buffer()
            self._update_radius_status(context)
            self._force_redraw(context)
            return True

        if self._event_enter(event):
            if self.radius_buffer:
                self._set_radius_from_buffer()
            self._coit_polygon(context)
            self.reset_tool(context, keep_sides=True)
            self._force_redraw(context)
            return True

        return False

    def _apply_sides_from_buffer(self):
        if not self.side_buffer:
            return False

        try:
            sides = int(self.side_buffer)
        except Exception:
            return False

        sides = max(MIN_SIDES, min(MAX_SIDES, sides))
        self.sides = sides
        self.side_buffer = ""

        print(f"[SU Polygon] sides set: {self.sides}")
        return True

    def _radius_from_buffer_m(self):
        if not self.radius_buffer:
            return None

        try:
            val = float(self.radius_buffer)
        except Exception:
            return None

        parsed = parse_length_value(self.radius_buffer, context=bpy.context) if parse_length_value else abs(val) / 1000.0
        return abs(parsed) if parsed is not None else None

    def _update_preview_from_radius_buffer(self):
        radius_m = self._radius_from_buffer_m()
        if radius_m is None:
            return False
        self._update_preview_from_radius(radius_m)
        return True

    def _set_radius_from_buffer(self):
        radius_m = self._radius_from_buffer_m()
        if radius_m is None:
            return False
        self._update_preview_from_radius(radius_m)
        return True

    # ------------------------------------------------------------------
    # Geometry helpers
    # ------------------------------------------------------------------

    def _safe_normal(self, n):
        if n is None or n.length < 1e-9:
            return Vector((0, 0, 1))
        return n.normalized()

    def _make_basis(self, normal):
        n = self._safe_normal(normal)
        ref = Vector((0, 0, 1))
        if abs(n.dot(ref)) > 0.95:
            ref = Vector((1, 0, 0))
        u = ref.cross(n).normalized()
        v = n.cross(u).normalized()
        return u, v, n

    def _ray_from_mouse(self, context, event):
        mouse = (event.mouse_region_x, event.mouse_region_y)
        ro = region_2d_to_origin_3d(context.region, context.region_data, mouse)
        rd = region_2d_to_vector_3d(context.region, context.region_data, mouse).normalized()
        return ro, rd

    def _ray_cast_scene(self, context, event):
        ro, rd = self._ray_from_mouse(context, event)
        depsgraph = context.evaluated_depsgraph_get()
        hit, loc, normal, index, obj, matrix = context.scene.ray_cast(depsgraph, ro, rd)

        if hit:
            if obj and obj.type == "MESH" and index >= 0:
                try:
                    nw = obj.matrix_world.to_3x3() @ obj.data.polygons[index].normal
                    return obj, loc, self._safe_normal(nw)
                except Exception:
                    return obj, loc, self._safe_normal(normal)
            return obj, loc, self._safe_normal(normal)

        return None, None, None

    def _intersect_world_xy(self, context, event):
        ro, rd = self._ray_from_mouse(context, event)
        n = Vector((0, 0, 1))
        den = rd.dot(n)
        if abs(den) < 1e-9:
            return ro + rd * 10.0
        t = -ro.z / den
        return ro + rd * t

    def _project_mouse_to_plane(self, context, event):
        if self.plane_origin is None:
            return self._intersect_world_xy(context, event)

        ro, rd = self._ray_from_mouse(context, event)
        den = rd.dot(self.plane_n)
        if abs(den) < 1e-9:
            return self.plane_origin

        t = (self.plane_origin - ro).dot(self.plane_n) / den
        return ro + rd * t

    def _polygon_points(self, center, radius, sides):
        pts = []
        sides = max(MIN_SIDES, min(MAX_SIDES, int(sides)))

        # 顶点朝向 plane_u，便于和圆工具一致。
        for i in range(sides):
            a = math.tau * i / sides
            pts.append(
                center
                + self.plane_u * (math.cos(a) * radius)
                + self.plane_v * (math.sin(a) * radius)
            )

        return pts

    def _update_preview_from_mouse(self, context, event):
        if self.center is None:
            return

        # 用户已经开始输入半径时，鼠标移动不再覆盖输入半径。
        if self.radius_buffer:
            return

        p = self._project_mouse_to_plane(context, event)
        self.radius = max((p - self.center).length, MIN_RADIUS)
        self.preview_points = self._polygon_points(self.center, self.radius, self.sides)

    def _update_preview_from_radius(self, radius_m):
        if self.center is None:
            return
        self.radius = max(abs(radius_m), MIN_RADIUS)
        self.preview_points = self._polygon_points(self.center, self.radius, self.sides)

    # ------------------------------------------------------------------
    # Create mesh
    # ------------------------------------------------------------------

    def _create_face_in_object(self, context, obj, points_world):
        if not obj or obj.type != "MESH" or obj.mode != "OBJECT":
            return False

        bm = bmesh.new()
        bm.from_mesh(obj.data)

        try:
            inv = obj.matrix_world.inverted()
            verts = [bm.verts.new(inv @ p) for p in points_world]
            bm.verts.ensure_lookup_table()

            try:
                bm.faces.new(verts)
            except ValueError:
                bm.faces.new(list(reversed(verts)))

            bm.normal_update()
            try:
                bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
            except Exception:
                pass

            bm.to_mesh(obj.data)
            obj.data.update()

            return True

        except Exception as e:
            print(f"[SU Polygon] create in object failed: {e}")
            return False

        finally:
            bm.free()

    def _create_new_object(self, context, points_world):
        mesh = bpy.data.meshes.new("SU_Polygon_Mesh")
        obj = bpy.data.objects.new("SU_Polygon", mesh)
        context.collection.objects.link(obj)

        verts = [tuple(p) for p in points_world]
        faces = [list(range(len(points_world)))]
        mesh.from_pydata(verts, [], faces)
        mesh.update()

        bpy.ops.object.select_all(action='DESELECT')
        obj.select_set(True)
        context.view_layer.objects.active = obj

        return obj

    def _coit_polygon(self, context):
        if self.center is None:
            return False

        # 确保最终创建时使用当前 self.sides。
        self.preview_points = self._polygon_points(self.center, self.radius, self.sides)

        if not self.preview_points or len(self.preview_points) < 3:
            return False

        ok = False

        if self.target_obj and self.target_obj.type == "MESH" and self.target_obj.mode == "OBJECT":
            ok = self._create_face_in_object(context, self.target_obj, self.preview_points)

        if not ok:
            self._create_new_object(context, self.preview_points)
            ok = True

        if ok:
            try:
                bpy.ops.ed.undo_push(message="SU Polygon")
            except Exception:
                pass
            print(f"[SU Polygon] created radius={self.radius:.6f} sides={self.sides}")

        return ok

    # ------------------------------------------------------------------
    # Start radius phase
    # ------------------------------------------------------------------

    def _begin_polygon_center(self, context, event):
        if self.side_buffer:
            self._apply_sides_from_buffer()

        obj, loc, normal = self._ray_cast_scene(context, event)

        if loc is None:
            loc = self._intersect_world_xy(context, event)
            normal = Vector((0, 0, 1))
            obj = None

        self.center = loc.copy()
        self.plane_origin = self.center.copy()
        self.target_obj = obj if obj and obj.type == "MESH" else None

        self.plane_u, self.plane_v, self.plane_n = self._make_basis(normal)

        self.radius = DEFAULT_RADIUS
        self.preview_points = self._polygon_points(self.center, self.radius, self.sides)

        self.stage = 1
        self.radius_buffer = ""

        self._update_radius_status(context)
        self._force_redraw(context)
        return True

    def _adjust_sides(self, delta):
        self.sides = max(MIN_SIDES, min(MAX_SIDES, self.sides + delta))
        if self.center:
            self.preview_points = self._polygon_points(self.center, self.radius, self.sides)

    # ------------------------------------------------------------------
    # Modal
    # ------------------------------------------------------------------

    def on_modal(self, context, event):
        # stage 0 即使只是移动鼠标，也刷新 HUD，确保激活后持续可见。
        if self.stage == 0 and event.type == "MOUSEMOVE":
            self._update_side_status(context)
            self._force_redraw(context)
            return {'RUNNING_MODAL'}

        # +/- 调整边数，任何阶段都可用。
        if event.value == "PRESS" and event.type in {"PLUS", "NUMPAD_PLUS", "EQUAL"}:
            self._adjust_sides(1)
            if self.stage == 0:
                self._update_side_status(context)
            self._force_redraw(context)
            return {'RUNNING_MODAL'}

        if event.value == "PRESS" and event.type in {"MINUS", "NUMPAD_MINUS"}:
            self._adjust_sides(-1)
            if self.stage == 0:
                self._update_side_status(context)
            self._force_redraw(context)
            return {'RUNNING_MODAL'}

        # stage 0：中心前，数字输入为边数。
        if self.stage == 0:
            if self._handle_side_input(context, event):
                return {'RUNNING_MODAL'}

        # stage 1：中心后，数字输入为半径。
        elif self.stage == 1:
            if self._handle_radius_input(context, event):
                return {'RUNNING_MODAL'}

            if event.type == "MOUSEMOVE":
                self._update_preview_from_mouse(context, event)
                self._force_redraw(context)

        return {'RUNNING_MODAL'}

    def on_confirm(self, context, event):
        if self.stage == 0:
            self._begin_polygon_center(context, event)
            self._force_redraw(context)
            return False

        if self.stage == 1:
            # 点击确认时，如果已有半径输入但未 Enter，先应用输入半径。
            if self.radius_buffer:
                self._set_radius_from_buffer()

            self._coit_polygon(context)
            self.reset_tool(context, keep_sides=True)
            self._force_redraw(context)
            return False

        return False

    # ------------------------------------------------------------------
    # Draw
    # ------------------------------------------------------------------

    def draw_overlay_3d(self, context):
        if not hasattr(self, "renderer"):
            return

        if self.stage == 1 and self.preview_points:
            self.renderer.draw_2d_lines(
                self.preview_points + [self.preview_points[0]],
                color=(0.15, 1.0, 1.0, 1.0),
                line_width=3.5
            )
            if self.center:
                self.renderer.draw_2d_lines(
                    [self.center, self.preview_points[0]],
                    color=(1.0, 0.85, 0.1, 0.9),
                    line_width=2.0
                )

    def draw_overlay_2d(self, context):
        if not hasattr(self, "renderer"):
            return

        if self.stage == 0:
            text = f"多边形工具 | 边数输入: {self._side_display_value()}"
            if self.side_buffer:
                text += " | Enter确认，或直接点击中心"
            else:
                text += " | 默认值，可直接点击中心"
        else:
            text = f"多边形工具 | 半径: {self.radius * 1000:.0f} | 边数: {self.sides}"
            if self.radius_buffer:
                text += f" | 半径输入: {self.radius_buffer}"
            else:
                text += " | 输入半径或鼠标拖拽"
            text += " | Enter/点击创建"

        if self.stage != 0:
            value = self.radius_buffer if self.radius_buffer else f"{self.radius * 1000:.0f}mm"
            draw_measurement_hud(self.renderer, "多边形半径", value, f"边数 {self.sides}", "Enter/点击创建", value_color=HUD_DISTANCE_COLOR)
        else:
            self.renderer.draw_text(
                text,
                x=40,
                y=40,
                font_size=22,
                color=(1.0, 1.0, 0.0, 1.0)
            )


def register():
    bpy.utils.register_class(SUPolygonTool)


def unregister():
    bpy.utils.unregister_class(SUPolygonTool)
