
# su_modeling_mode/tools/snap_pushpull_ref_tool.py
# -*- coding: utf-8 -*-
"""
SU Snap PushPull Reference Tool V2

V24 更新：
- 更贴近正式推拉逻辑；
- 推拉方向固定为选中面的法线方向；
- 吸附点只作为距离参考；
- 鼠标实时预览距离；
- X 反向；
- Backspace 取消当前推拉；
- 仍是参考测试工具，不替代正式 pushpull_tool。
"""

import bpy
import bmesh
from mathutils import Vector
from bpy_extras.view3d_utils import region_2d_to_origin_3d, region_2d_to_vector_3d

from .base_tool import SUBaseTool
from ..core.overlay_renderer import GhostRenderer
from ..core.snap_engine import make_default_snap_engine


MIN_DISTANCE = 0.0005


class SUSnapPushPullRefTool(SUBaseTool):
    bl_idname = "su_mode.snap_pushpull_ref_tool"
    bl_label = "SU Snap PushPull Reference Tool"

    def on_invoke(self, context, event):
        self.renderer = GhostRenderer()
        self.snap_engine = make_default_snap_engine(context, pixel_radius=34.0)

        self.obj = None
        self.face_index = -1
        self.face_center = None
        self.face_normal = None
        self.distance = 0.0
        self.preview_points = []
        self.current_snap = None
        self.stage = 0
        self.reverse = False

        context.workspace.status_text_set("吸附推拉参考 V2：点击要推拉的面")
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

    def _ray_cast(self, context, event):
        ro, rd = self._ray_from_mouse(context, event)
        deps = context.evaluated_depsgraph_get()

        try:
            hit, loc, normal, idx, obj, mat = context.scene.ray_cast(deps, ro, rd)
        except Exception:
            return None, None, None, -1

        if hit and obj and obj.type == "MESH" and idx >= 0:
            try:
                n = (obj.matrix_world.to_3x3() @ obj.data.polygons[idx].normal).normalized()
                c = obj.matrix_world @ obj.data.polygons[idx].center
                return obj, c, n, idx
            except Exception:
                return obj, loc.copy(), normal.normalized(), idx

        return None, None, None, -1

    def _mouse_distance(self, context, event):
        if self.face_center is None or self.face_normal is None:
            return 0.0

        mouse = (event.mouse_region_x, event.mouse_region_y)
        self.current_snap = self.snap_engine.find_nearest(context, mouse)

        if self.current_snap:
            d = (self.current_snap.world - self.face_center).dot(self.face_normal)
            return -d if self.reverse else d

        ro, rd = self._ray_from_mouse(context, event)

        # 兜底：将鼠标射线投到经过 face_center 的法线参考平面，
        # 通过该点相对于 face_center 的法线投影估算距离。
        den = rd.dot(self.face_normal)
        if abs(den) > 1e-9:
            p = ro + rd * ((self.face_center - ro).dot(self.face_normal) / den)
            d = (p - self.face_center).dot(self.face_normal)
            return -d if self.reverse else d

        return self.distance

    def _begin_face(self, context, event):
        obj, c, n, idx = self._ray_cast(context, event)

        if not obj:
            context.workspace.status_text_set("吸附推拉参考 V2：没有点到 Mesh 面")
            return False

        self.obj = obj
        self.face_center = c.copy()
        self.face_normal = n.copy()
        self.face_index = idx
        self.stage = 1
        self.distance = 0.0
        self.preview_points = [self.face_center, self.face_center]

        context.workspace.status_text_set("吸附推拉参考 V2：移动到参考点，点击确认 | X反向")
        return True

    def _update_preview(self, context, event):
        if self.stage != 1:
            return

        self.distance = self._mouse_distance(context, event)
        self.preview_points = [
            self.face_center,
            self.face_center + self.face_normal * self.distance
        ]

    def _extrude_face(self, context):
        if not self.obj or self.face_index < 0 or abs(self.distance) < MIN_DISTANCE:
            return False

        bm = bmesh.new()
        bm.from_mesh(self.obj.data)

        try:
            bm.faces.ensure_lookup_table()

            if self.face_index >= len(bm.faces):
                return False

            face = bm.faces[self.face_index]
            local_normal = (self.obj.matrix_world.inverted().to_3x3() @ self.face_normal).normalized()

            geom = bmesh.ops.extrude_face_region(bm, geom=[face])
            verts = [g for g in geom["geom"] if isinstance(g, bmesh.types.BMVert)]

            bmesh.ops.translate(bm, verts=verts, vec=local_normal * self.distance)

            bm.normal_update()
            try:
                bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
            except Exception:
                pass

            bm.to_mesh(self.obj.data)
            self.obj.data.update()

            try:
                bpy.ops.object.select_all(action='DESELECT')
                self.obj.select_set(True)
                context.view_layer.objects.active = self.obj
                bpy.ops.ed.undo_push(message="SU Snap PushPull Reference V2")
            except Exception:
                pass

            return True

        except Exception as e:
            print(f"[SU SnapPushPullRef V2] extrude failed: {e}")
            return False
        finally:
            bm.free()

    def _cancel(self, context):
        self.stage = 0
        self.obj = None
        self.face_index = -1
        self.face_center = None
        self.face_normal = None
        self.preview_points = []
        self.distance = 0.0
        context.workspace.status_text_set("吸附推拉参考 V2：已取消，点击要推拉的面")

    def on_modal(self, context, event):
        if event.value == "PRESS" and event.type == "X":
            self.reverse = not self.reverse
            self.distance = -self.distance
            self._redraw(context)
            return {'RUNNING_MODAL'}

        if event.value == "PRESS" and event.type == "BACK_SPACE":
            self._cancel(context)
            self._redraw(context)
            return {'RUNNING_MODAL'}

        if event.type == "MOUSEMOVE":
            if self.stage == 1:
                self._update_preview(context, event)
            self._redraw(context)
            return {'RUNNING_MODAL'}

        return {'RUNNING_MODAL'}

    def on_confirm(self, context, event):
        if self.stage == 0:
            self._begin_face(context, event)
        else:
            self._update_preview(context, event)
            self._extrude_face(context)
            self._cancel(context)
            context.workspace.status_text_set("吸附推拉参考 V2：完成，点击新的面")

        self._redraw(context)
        return False

    def _draw_cross(self, p, size=0.08, color=(0.2, 1.0, 0.2, 1.0), width=3.0):
        self.renderer.draw_2d_lines([p + Vector((-size, 0, 0)), p + Vector((size, 0, 0))], color=color, line_width=width)
        self.renderer.draw_2d_lines([p + Vector((0, -size, 0)), p + Vector((0, size, 0))], color=color, line_width=width)
        self.renderer.draw_2d_lines([p + Vector((0, 0, -size)), p + Vector((0, 0, size))], color=color, line_width=width)

    def draw_overlay_3d(self, context):
        if not hasattr(self, "renderer"):
            return

        if self.preview_points:
            self.renderer.draw_2d_lines(self.preview_points, color=(0.15, 1.0, 1.0, 1.0), line_width=4.0)
            self._draw_cross(self.preview_points[-1], color=(0.2, 1.0, 0.2, 1.0), width=4.0)

        if self.current_snap:
            self._draw_cross(self.current_snap.world, color=(0.2, 1.0, 0.2, 1.0), width=3.0)

    def draw_overlay_2d(self, context):
        if not hasattr(self, "renderer"):
            return

        text = "吸附推拉参考 V2 | "
        text += "点击面" if self.stage == 0 else f"距离 {self.distance:.4f}m | X反向"
        if self.current_snap:
            text += f" | {self.current_snap.display_label()}"

        self.renderer.draw_text(text, x=40, y=40, font_size=22, color=(1.0, 1.0, 0.0, 1.0))


def register():
    bpy.utils.register_class(SUSnapPushPullRefTool)


def unregister():
    bpy.utils.unregister_class(SUSnapPushPullRefTool)
