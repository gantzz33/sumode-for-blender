
# su_modeling_mode/tools/snap_rectangle_tool.py
# -*- coding: utf-8 -*-
"""
SU Snap Rectangle Tool V1

用途：
- 将 core.snap_engine 统一吸附引擎接入矩形绘制；
- 作为独立测试工具，不替换原 rectangle_tool；
- 用于验证“吸附 + 平面识别 + 矩形建模”的手感；
- 稳定后再把逻辑合并进正式矩形工具。

功能：
1. 第一角点支持统一吸附：
   - Mesh 顶点
   - Mesh 边中点
   - Mesh 面中心
   - 对象原点
   - 包围盒中心
   - Curve 锚点
2. 第二对角点支持统一吸附；
3. 鼠标靠近吸附点时绿色高亮；
4. 若第一点点击已有 Mesh 面，则矩形落在该面平面；
5. 若第一点点击空白区域，则矩形落在世界 XY 平面；
6. 支持按当前视图/面法线生成局部 U/V 基底；
7. 生成独立 Mesh 面；
8. 生成后自动把 Origin 移到几何中心；
9. Enter / 鼠标点击确认；
10. ESC / 切换工具退出。

限制：
- V1 不切入已有面；
- V1 不写入目标 Mesh；
- V1 不替代正式 rectangle_tool；
- 后续 V2 可接入 topology_split，让吸附矩形也能在已有面上切分子面。
"""

import bpy
import bmesh
from mathutils import Vector
from bpy_extras.view3d_utils import (
    region_2d_to_origin_3d,
    region_2d_to_vector_3d,
)

from .base_tool import SUBaseTool
from ..core.overlay_renderer import GhostRenderer
from ..core.snap_engine import SUSnapEngine


MIN_SIZE = 0.0005


class SUSnapRectangleTool(SUBaseTool):
    bl_idname = "su_mode.snap_rectangle_tool"
    bl_label = "SU Snap Rectangle Tool"

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def on_invoke(self, context, event):
        self.renderer = GhostRenderer()

        self.snap_engine = SUSnapEngine(
            pixel_radius=30.0,
            use_vertices=True,
            use_edge_midpoints=True,
            use_face_centers=True,
            use_object_origin=True,
            use_bounds_center=True,
            use_curve_points=True,
            use_curve_handles=False,
        )

        self.stage = 0
        # stage 0: 等待第一角点
        # stage 1: 等待第二对角点

        self.first_point = None
        self.second_point = None
        self.preview_points = []
        self.current_snap = None

        self.plane_origin = None
        self.plane_n = Vector((0, 0, 1))
        self.plane_u = Vector((1, 0, 0))
        self.plane_v = Vector((0, 1, 0))

        context.workspace.status_text_set(
            "吸附矩形工具 V1：点击第一角点 | 支持顶点/中点/面中心/对象中心吸附"
        )

        self._force_redraw(context)
        print("[SU SnapRectangle] V1 invoked")
        return True

    # ------------------------------------------------------------------
    # Redraw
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

    # ------------------------------------------------------------------
    # Mouse / plane helpers
    # ------------------------------------------------------------------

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
                    nw = obj.matrix_world.to_3x3() @ obj.data.polygons[index].normal
                    return obj, loc.copy(), nw.normalized(), index
                except Exception:
                    return obj, loc.copy(), normal.normalized(), index

            return obj, loc.copy(), normal.normalized(), index

        return None, None, None, -1

    def _intersect_world_xy(self, context, event):
        ro, rd = self._ray_from_mouse(context, event)
        n = Vector((0, 0, 1))
        den = rd.dot(n)

        if abs(den) < 1e-9:
            return ro + rd * 10.0

        t = -ro.z / den
        return ro + rd * t

    def _project_mouse_to_plane(self, context, event):
        ro, rd = self._ray_from_mouse(context, event)

        if self.plane_origin is None:
            return self._intersect_world_xy(context, event)

        den = rd.dot(self.plane_n)

        if abs(den) < 1e-9:
            return self.plane_origin.copy()

        t = (self.plane_origin - ro).dot(self.plane_n) / den
        return ro + rd * t

    def _make_basis_from_normal(self, normal, view_dir=None):
        n = normal.normalized() if normal and normal.length > 1e-9 else Vector((0, 0, 1))

        # 尽量让 U/V 稳定。优先使用世界 X 作为参考；若接近平行则换世界 Y。
        ref = Vector((1, 0, 0))
        if abs(ref.dot(n)) > 0.95:
            ref = Vector((0, 1, 0))

        u = ref - n * ref.dot(n)

        if u.length < 1e-9:
            u = Vector((1, 0, 0))

        u.normalize()
        v = n.cross(u).normalized()

        return u, v, n

    def _point_from_mouse_or_snap(self, context, event, project_to_plane=False):
        mouse_xy = (event.mouse_region_x, event.mouse_region_y)
        self.current_snap = self.snap_engine.find_nearest(context, mouse_xy)

        if self.current_snap:
            p = self.current_snap.world.copy()

            if project_to_plane and self.plane_origin is not None:
                # 将吸附点投影到当前矩形平面，避免吸附到不同深度导致矩形离面。
                d = (p - self.plane_origin).dot(self.plane_n)
                p = p - self.plane_n * d

            return p

        if project_to_plane:
            return self._project_mouse_to_plane(context, event)

        obj, loc, normal, index = self._ray_cast_scene(context, event)

        if loc is not None:
            return loc.copy()

        return self._intersect_world_xy(context, event)

    # ------------------------------------------------------------------
    # Rectangle math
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

    def _rect_points_from_diagonal(self, p1, p2):
        """
        基于 p1 到 p2 的对角点，按当前 plane_u / plane_v 生成矩形四点。
        """
        if p1 is None or p2 is None:
            return []

        d = p2 - p1
        u_len = d.dot(self.plane_u)
        v_len = d.dot(self.plane_v)

        p0 = p1
        p1u = p1 + self.plane_u * u_len
        p2uv = p1 + self.plane_u * u_len + self.plane_v * v_len
        p3v = p1 + self.plane_v * v_len

        return [p0, p1u, p2uv, p3v]

    def _update_preview(self, context, event):
        if self.stage != 1 or self.first_point is None:
            return

        p = self._point_from_mouse_or_snap(context, event, project_to_plane=True)
        self.second_point = p.copy()
        self.preview_points = self._rect_points_from_diagonal(self.first_point, self.second_point)

    def _preview_valid(self):
        if len(self.preview_points) != 4:
            return False

        a = (self.preview_points[1] - self.preview_points[0]).length
        b = (self.preview_points[3] - self.preview_points[0]).length

        return a >= MIN_SIZE and b >= MIN_SIZE

    # ------------------------------------------------------------------
    # Object creation
    # ------------------------------------------------------------------

    def _center_origin_to_mesh_geometry(self, obj):
        if not obj or obj.type != "MESH" or not obj.data.vertices:
            return False

        old_mw = obj.matrix_world.copy()
        pts = [old_mw @ v.co for v in obj.data.vertices]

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

        center_world = (min_v + max_v) * 0.5

        new_mw = old_mw.copy()
        new_mw.translation = center_world
        inv_new = new_mw.inverted()

        try:
            for v in obj.data.vertices:
                world = old_mw @ v.co
                v.co = inv_new @ world

            obj.matrix_world = new_mw
            obj.data.update()
            return True

        except Exception as e:
            print(f"[SU SnapRectangle] center origin failed: {e}")
            return False

    def _create_rectangle_object(self, context):
        if not self._preview_valid():
            return None

        mesh = bpy.data.meshes.new("SU_Snap_Rectangle_Mesh")
        obj = bpy.data.objects.new("SU_Snap_Rectangle", mesh)
        context.collection.objects.link(obj)

        verts = [tuple(p) for p in self.preview_points]
        faces = [(0, 1, 2, 3)]

        mesh.from_pydata(verts, [], faces)
        mesh.update()

        self._center_origin_to_mesh_geometry(obj)

        try:
            bpy.ops.object.select_all(action='DESELECT')
            obj.select_set(True)
            context.view_layer.objects.active = obj
        except Exception:
            pass

        try:
            bpy.ops.ed.undo_push(message="SU Snap Rectangle")
        except Exception:
            pass

        return obj

    # ------------------------------------------------------------------
    # Workflow
    # ------------------------------------------------------------------

    def _begin_first_point(self, context, event):
        p = self._point_from_mouse_or_snap(context, event, project_to_plane=False)

        self.first_point = p.copy()
        self.second_point = None
        self.preview_points = []

        self._set_plane_from_first_click(context, event, self.first_point)

        self.stage = 1
        context.workspace.status_text_set("吸附矩形 V1：点击对角点 | 支持吸附")
        self._force_redraw(context)
        return True

    def _finish_rectangle(self, context, event):
        self._update_preview(context, event)

        if not self._preview_valid():
            context.workspace.status_text_set("吸附矩形 V1：矩形尺寸太小")
            return False

        obj = self._create_rectangle_object(context)

        if obj:
            context.workspace.status_text_set("吸附矩形 V1：已创建矩形面，点击可继续创建")
            print("[SU SnapRectangle] rectangle created")

        # 重置但保留工具激活。
        self.stage = 0
        self.first_point = None
        self.second_point = None
        self.preview_points = []
        self.current_snap = None
        self.plane_origin = None

        self._force_redraw(context)
        return True

    # ------------------------------------------------------------------
    # Modal
    # ------------------------------------------------------------------

    def on_modal(self, context, event):
        if event.type == "MOUSEMOVE":
            if self.stage == 0:
                self._point_from_mouse_or_snap(context, event, project_to_plane=False)

                if self.current_snap:
                    context.workspace.status_text_set(f"吸附矩形 V1：{self.current_snap.display_label()} | 点击第一角点")
                else:
                    context.workspace.status_text_set("吸附矩形 V1：自由点 | 点击第一角点")

            elif self.stage == 1:
                self._update_preview(context, event)

                if self.current_snap:
                    context.workspace.status_text_set(f"吸附矩形 V1：{self.current_snap.display_label()} | 点击对角点")
                else:
                    context.workspace.status_text_set("吸附矩形 V1：自由点 | 点击对角点")

            self._force_redraw(context)
            return {'RUNNING_MODAL'}

        if event.value == "PRESS" and event.type in {"RET", "NUMPAD_ENTER"}:
            if self.stage == 1:
                self._finish_rectangle(context, event)
            return {'RUNNING_MODAL'}

        if event.value == "PRESS" and event.type == "BACK_SPACE":
            self.stage = 0
            self.first_point = None
            self.second_point = None
            self.preview_points = []
            self.current_snap = None
            context.workspace.status_text_set("吸附矩形 V1：已取消当前矩形，点击第一角点")
            self._force_redraw(context)
            return {'RUNNING_MODAL'}

        return {'RUNNING_MODAL'}

    def on_confirm(self, context, event):
        if self.stage == 0:
            self._begin_first_point(context, event)
            return False

        if self.stage == 1:
            self._finish_rectangle(context, event)
            return False

        return False

    # ------------------------------------------------------------------
    # Draw
    # ------------------------------------------------------------------

    def _draw_cross(self, p, size=0.07, color=(0.2, 1.0, 0.2, 1.0), width=3.0):
        if not hasattr(self, "renderer"):
            return

        self.renderer.draw_2d_lines(
            [p + Vector((-size, 0, 0)), p + Vector((size, 0, 0))],
            color=color,
            line_width=width
        )
        self.renderer.draw_2d_lines(
            [p + Vector((0, -size, 0)), p + Vector((0, size, 0))],
            color=color,
            line_width=width
        )
        self.renderer.draw_2d_lines(
            [p + Vector((0, 0, -size)), p + Vector((0, 0, size))],
            color=color,
            line_width=width
        )

    def _draw_square_marker(self, p, size=0.09, color=(0.2, 1.0, 0.2, 1.0), width=3.5):
        if not hasattr(self, "renderer"):
            return

        pts = [
            p + Vector((-size, -size, 0)),
            p + Vector(( size, -size, 0)),
            p + Vector(( size,  size, 0)),
            p + Vector((-size,  size, 0)),
            p + Vector((-size, -size, 0)),
        ]

        self.renderer.draw_2d_lines(pts, color=color, line_width=width)

    def draw_overlay_3d(self, context):
        if not hasattr(self, "renderer"):
            return

        if self.first_point is not None:
            self._draw_cross(self.first_point, size=0.065, color=(1.0, 0.85, 0.1, 1.0), width=3.0)

        if self.stage == 1 and len(self.preview_points) == 4:
            pts = self.preview_points + [self.preview_points[0]]
            self.renderer.draw_2d_lines(
                pts,
                color=(0.15, 1.0, 1.0, 1.0),
                line_width=3.5
            )

        if self.current_snap:
            p = self.current_snap.world.copy()

            if self.stage == 1 and self.plane_origin is not None:
                d = (p - self.plane_origin).dot(self.plane_n)
                p = p - self.plane_n * d

            self._draw_square_marker(p, size=0.085, color=(0.2, 1.0, 0.2, 1.0), width=3.5)
            self._draw_cross(p, size=0.055, color=(0.2, 1.0, 0.2, 1.0), width=3.0)

    def draw_overlay_2d(self, context):
        if not hasattr(self, "renderer"):
            return

        if self.stage == 0:
            text = "吸附矩形 V1 | 点击第一角点"
        else:
            text = "吸附矩形 V1 | 点击对角点 | Enter确认 | Backspace取消"

        if self.current_snap:
            text += f" | {self.current_snap.display_label()}"

        self.renderer.draw_text(
            text,
            x=40,
            y=40,
            font_size=22,
            color=(1.0, 1.0, 0.0, 1.0)
        )


def register():
    bpy.utils.register_class(SUSnapRectangleTool)


def unregister():
    bpy.utils.unregister_class(SUSnapRectangleTool)
