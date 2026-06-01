
# su_modeling_mode/tools/eraser_tool.py
# -*- coding: utf-8 -*-
"""
SU Eraser Tool

修复重点：
1. 擦除面内分割线时，不再删除整个面；
2. 如果边两侧是共面面，则 dissolve 该边，把两个面合并成一个面；
3. 如果是 loose edge，只删除边；
4. 如果是折角边/非共面边/非流形边，才保守删除关联面；
5. Shift + 点击面：删除面但保留边界；
6. 删除后清理孤立点，并写入 Undo 栈。

这更接近 SketchUp 橡皮擦：
- 擦共面分割线 = 合并面；
- 擦边界/折角线 = 删除边相关面或形成开口；
- Shift = 只删面。
"""

import bpy
import bmesh
from mathutils import Vector
from bpy_extras.view3d_utils import (
    region_2d_to_origin_3d,
    region_2d_to_vector_3d,
    location_3d_to_region_2d,
)

from .base_tool import SUBaseTool
from ..core.overlay_renderer import GhostRenderer


EDGE_PICK_PX = 12.0
COPLANAR_DOT = 0.9995
COPLANAR_DIST = 0.001


class SUEraserTool(SUBaseTool):
    bl_idname = "su_mode.eraser_tool"
    bl_label = "SU Eraser Tool"

    def reset_tool(self, context):
        self.hit_obj = None
        self.hit_face_index = -1
        self.hit_edge_key = None
        self.hit_edge_world = []
        self.hit_face_world = []
        self.hover_label = ""
        context.workspace.status_text_set("橡皮擦：点击边/面删除 | 共面分割线会合并面 | Shift=只删面")

    def on_invoke(self, context, event):
        self.renderer = GhostRenderer()
        self.reset_tool(context)
        return True

    # ------------------------------------------------------------------
    # Math helpers
    # ------------------------------------------------------------------

    def _safe_normal(self, v):
        if v.length < 1e-9:
            return Vector((0, 0, 1))
        return v.normalized()

    def _face_center_world(self, obj, face):
        mw = obj.matrix_world
        return sum((mw @ v.co for v in face.verts), Vector((0, 0, 0))) / max(1, len(face.verts))

    def _face_normal_world(self, obj, face):
        return self._safe_normal(obj.matrix_world.to_3x3() @ face.normal)

    def _faces_are_coplanar(self, obj, f1, f2):
        n1 = self._face_normal_world(obj, f1)
        n2 = self._face_normal_world(obj, f2)

        if abs(n1.dot(n2)) < COPLANAR_DOT:
            return False

        c1 = self._face_center_world(obj, f1)
        c2 = self._face_center_world(obj, f2)

        return abs((c2 - c1).dot(n1)) <= COPLANAR_DIST

    # ------------------------------------------------------------------
    # Picking
    # ------------------------------------------------------------------

    def _screen_dist_to_segment_2d(self, mouse_2d, a_2d, b_2d):
        ab = b_2d - a_2d
        if ab.length < 1e-9:
            return (mouse_2d - a_2d).length

        t = max(0.0, min(1.0, (mouse_2d - a_2d).dot(ab) / ab.dot(ab)))
        c = a_2d + ab * t
        return (mouse_2d - c).length

    def _screen_dist_to_segment(self, context, p_world, a_world, b_world):
        region = context.region
        rv3d = context.region_data

        p2 = location_3d_to_region_2d(region, rv3d, p_world)
        a2 = location_3d_to_region_2d(region, rv3d, a_world)
        b2 = location_3d_to_region_2d(region, rv3d, b_world)

        if p2 is None or a2 is None or b2 is None:
            return 1e9

        return self._screen_dist_to_segment_2d(
            Vector((p2.x, p2.y)),
            Vector((a2.x, a2.y)),
            Vector((b2.x, b2.y)),
        )

    def _ray_cast_face(self, context, event):
        region = context.region
        rv3d = context.region_data
        mouse = (event.mouse_region_x, event.mouse_region_y)
        depsgraph = context.evaluated_depsgraph_get()

        ro = region_2d_to_origin_3d(region, rv3d, mouse)
        rd = region_2d_to_vector_3d(region, rv3d, mouse).normalized()

        hit, loc, normal, index, obj, matrix = context.scene.ray_cast(depsgraph, ro, rd)
        if hit and obj and obj.type == "MESH" and index >= 0:
            return obj, index, loc, matrix

        return None, -1, None, None

    def _find_nearest_edge_on_hit_face(self, context, event, obj, face_index):
        if not obj or obj.type != "MESH" or face_index < 0:
            return None, []

        mesh = obj.data
        if face_index >= len(mesh.polygons):
            return None, []

        mw = obj.matrix_world
        poly = mesh.polygons[face_index]
        mouse_world = self._ray_cast_face(context, event)[2]
        if mouse_world is None:
            return None, []

        best = None
        best_dist = EDGE_PICK_PX
        best_world = []

        verts = list(poly.vertices)
        for i in range(len(verts)):
            v1_idx = verts[i]
            v2_idx = verts[(i + 1) % len(verts)]
            a = mw @ mesh.vertices[v1_idx].co
            b = mw @ mesh.vertices[v2_idx].co

            d = self._screen_dist_to_segment(context, mouse_world, a, b)
            if d < best_dist:
                best_dist = d
                best = tuple(sorted((v1_idx, v2_idx)))
                best_world = [a, b]

        return best, best_world

    def _find_nearest_loose_or_visible_edge(self, context, event):
        """
        面被删除后，剩下的边没有可 ray_cast 的面。
        原逻辑只能先命中面，再从面边界里找边，所以 loose edge 永远无法被识别。
        这里增加一个屏幕空间边拾取兜底：当没有命中面时，扫描可见 mesh 边，
        只要鼠标足够靠近，就允许橡皮擦继续删除这些线。
        """
        region = context.region
        rv3d = context.region_data
        mouse = Vector((event.mouse_region_x, event.mouse_region_y))

        best_obj = None
        best_key = None
        best_world = []
        best_dist = EDGE_PICK_PX

        for obj in context.scene.objects:
            if not obj or obj.type != "MESH":
                continue
            try:
                if not obj.visible_get():
                    continue
            except Exception:
                pass

            mesh = obj.data
            mw = obj.matrix_world

            for edge in mesh.edges:
                v1_idx, v2_idx = edge.vertices
                a = mw @ mesh.vertices[v1_idx].co
                b = mw @ mesh.vertices[v2_idx].co

                a2 = location_3d_to_region_2d(region, rv3d, a)
                b2 = location_3d_to_region_2d(region, rv3d, b)
                if a2 is None or b2 is None:
                    continue

                d = self._screen_dist_to_segment_2d(
                    mouse,
                    Vector((a2.x, a2.y)),
                    Vector((b2.x, b2.y)),
                )

                if d < best_dist:
                    best_dist = d
                    best_obj = obj
                    best_key = tuple(sorted((v1_idx, v2_idx)))
                    best_world = [a, b]

        return best_obj, best_key, best_world

    def _update_hover(self, context, event):
        self.hit_obj = None
        self.hit_face_index = -1
        self.hit_edge_key = None
        self.hit_edge_world = []
        self.hit_face_world = []
        self.hover_label = ""

        obj, face_index, loc, matrix = self._ray_cast_face(context, event)

        if not obj:
            # 没有命中面时，尝试拾取 loose edge / 裸边。
            # 这是“擦掉面后剩下的线无法继续擦除”的核心修复。
            if not event.shift:
                edge_obj, edge_key, edge_world = self._find_nearest_loose_or_visible_edge(context, event)
                if edge_obj and edge_key:
                    self.hit_obj = edge_obj
                    self.hit_edge_key = edge_key
                    self.hit_edge_world = edge_world
                    self.hover_label = "擦除线"
            return

        self.hit_obj = obj
        self.hit_face_index = face_index

        mesh = obj.data
        if 0 <= face_index < len(mesh.polygons):
            poly = mesh.polygons[face_index]
            self.hit_face_world = [obj.matrix_world @ mesh.vertices[i].co for i in poly.vertices]

        # Shift = 只删面，不拾取边
        if not event.shift:
            edge_key, edge_world = self._find_nearest_edge_on_hit_face(context, event, obj, face_index)
            if edge_key:
                self.hit_edge_key = edge_key
                self.hit_edge_world = edge_world
                self.hover_label = "擦除边 / 合并共面"
                return

        self.hover_label = "删除面"

    # ------------------------------------------------------------------
    # Delete / Dissolve
    # ------------------------------------------------------------------

    def _cleanup_isolated_verts(self, bm):
        isolated = [v for v in bm.verts if not v.link_edges and not v.link_faces]
        if isolated:
            bmesh.ops.delete(bm, geom=isolated, context='VERTS')

    def _find_bmesh_edge_by_key(self, bm, edge_key):
        if not edge_key:
            return None

        v1_idx, v2_idx = edge_key
        if v1_idx >= len(bm.verts) or v2_idx >= len(bm.verts):
            return None

        v1 = bm.verts[v1_idx]
        v2 = bm.verts[v2_idx]

        for e in v1.link_edges:
            if v2 in e.verts:
                return e

        return None

    def _dissolve_coplanar_edge(self, obj, bm, edge):
        """
        擦除共面分割线：合并两侧面。

        返回：
        - True: 已处理
        - False: 不适合 dissolve
        """
        if not edge:
            return False

        if len(edge.link_faces) != 2:
            return False

        f1, f2 = edge.link_faces

        if not self._faces_are_coplanar(obj, f1, f2):
            return False

        try:
            bmesh.ops.dissolve_edges(
                bm,
                edges=[edge],
                use_verts=False,
                use_face_split=False
            )
            return True
        except Exception as e:
            print(f"[SU Eraser] dissolve coplanar edge failed: {e}")
            return False

    def _delete_loose_edge(self, bm, edge):
        if edge and len(edge.link_faces) == 0:
            bmesh.ops.delete(bm, geom=[edge], context='EDGES')
            return True
        return False

    def _delete_hard_edge_with_faces(self, bm, edge):
        """
        非共面折角边/非流形边：
        删除相关面，形成开口。
        """
        if not edge:
            return False

        geom = []

        for f in list(edge.link_faces):
            geom.append(f)

        if not geom:
            geom.append(edge)
            context = 'EDGES'
        else:
            context = 'FACES'

        try:
            bmesh.ops.delete(bm, geom=geom, context=context)
            return True
        except Exception as e:
            print(f"[SU Eraser] delete hard edge failed: {e}")
            return False

    def _delete_face_only(self, bm):
        if self.hit_face_index < 0 or self.hit_face_index >= len(bm.faces):
            return False

        face = bm.faces[self.hit_face_index]
        bmesh.ops.delete(bm, geom=[face], context='FACES_ONLY')
        return True

    def _delete_edge_or_face(self, context):
        obj = self.hit_obj
        if not obj or obj.type != "MESH":
            return False

        if context.active_object and context.active_object.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")

        bpy.ops.object.select_all(action='DESELECT')
        obj.select_set(True)
        context.view_layer.objects.active = obj

        bm = bmesh.new()
        bm.from_mesh(obj.data)
        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        bm.faces.ensure_lookup_table()

        changed = False
        operation = ""

        try:
            if self.hit_edge_key:
                edge = self._find_bmesh_edge_by_key(bm, self.hit_edge_key)

                if edge:
                    # 1. loose edge：只删除边
                    if self._delete_loose_edge(bm, edge):
                        changed = True
                        operation = "delete loose edge"

                    # 2. 共面分割线：dissolve 合并面
                    elif self._dissolve_coplanar_edge(obj, bm, edge):
                        changed = True
                        operation = "dissolve coplanar edge"

                    # 3. 折角/硬边：删除相关面
                    elif self._delete_hard_edge_with_faces(bm, edge):
                        changed = True
                        operation = "delete hard edge faces"

            else:
                # Shift 或普通面命中：删除面，保留边界
                if self._delete_face_only(bm):
                    changed = True
                    operation = "delete face"

            if changed:
                self._cleanup_isolated_verts(bm)
                bm.normal_update()

                try:
                    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
                except Exception:
                    pass

                bm.to_mesh(obj.data)
                obj.data.update()

                try:
                    bpy.ops.ed.undo_push(message=f"SU Eraser {operation}")
                except Exception:
                    pass

                print(f"[SU Eraser] {operation}")
                return True

            return False

        except Exception as e:
            print(f"[SU Eraser] delete failed: {e}")
            return False

        finally:
            bm.free()

    # ------------------------------------------------------------------
    # Modal
    # ------------------------------------------------------------------

    def on_modal(self, context, event):
        if event.type == "MOUSEMOVE":
            self._update_hover(context, event)
            context.area.tag_redraw()

        return {'RUNNING_MODAL'}

    def on_confirm(self, context, event):
        self._update_hover(context, event)
        self._delete_edge_or_face(context)
        self.reset_tool(context)
        context.area.tag_redraw()
        return False

    # ------------------------------------------------------------------
    # Draw
    # ------------------------------------------------------------------

    def draw_overlay_3d(self, context):
        if not hasattr(self, "renderer"):
            return

        if self.hit_edge_world:
            self.renderer.draw_2d_lines(
                self.hit_edge_world,
                color=(1.0, 0.05, 0.02, 1.0),
                line_width=5.0
            )
            return

        if self.hit_face_world:
            closed = self.hit_face_world + [self.hit_face_world[0]]
            self.renderer.draw_2d_lines(
                closed,
                color=(1.0, 0.35, 0.1, 1.0),
                line_width=3.0
            )

    def draw_overlay_2d(self, context):
        if not hasattr(self, "renderer"):
            return

        text = "橡皮擦"
        if self.hover_label:
            text += f" | {self.hover_label}"

        self.renderer.draw_text(
            text,
            x=40,
            y=40,
            font_size=24,
            color=(1.0, 0.8, 0.0, 1.0)
        )


def register():
    bpy.utils.register_class(SUEraserTool)


def unregister():
    bpy.utils.unregister_class(SUEraserTool)
