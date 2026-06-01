
# su_modeling_mode/tools/snap_line_tool.py
# -*- coding: utf-8 -*-
"""
SU Snap Line Tool V3 - Undo Segment + Closed Face

V24 更新：
- 连续画线逻辑更接近正式画线工具；
- Backspace 会真正删除上一段已经写入的边/顶点；
- 闭合时自动封面；
- 吸附能力来自统一 snap_engine；
- 仍作为测试工具，不替换正式 line_tool。

说明：
- V3 不做已有大面切分；
- 正式 line_tool 的复杂拓扑切分后续会直接合并 snap_engine。
"""

import bpy
import bmesh
from mathutils import Vector
from bpy_extras.view3d_utils import region_2d_to_origin_3d, region_2d_to_vector_3d

from .base_tool import SUBaseTool
from ..core.overlay_renderer import GhostRenderer
from ..core.snap_engine import make_default_snap_engine


MIN_LENGTH = 0.0005
SNAP_CLOSE_DISTANCE = 0.15


class SUSnapLineTool(SUBaseTool):
    bl_idname = "su_mode.snap_line_tool"
    bl_label = "SU Snap Line Tool"

    def on_invoke(self, context, event):
        self.renderer = GhostRenderer()
        self.snap_engine = make_default_snap_engine(context, pixel_radius=30.0)

        self.obj = None
        self.points = []
        self.created_indices = []  # list of (v0_index, v1_index, edge_index maybe None)
        self.preview_point = None
        self.current_snap = None
        self.close_snap_active = False

        context.workspace.status_text_set("吸附画线 V3：点击起点")
        self._redraw(context)
        print("[SU SnapLine] V3 invoked")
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

    def _ray_cast_scene(self, context, event):
        ro, rd = self._ray_from_mouse(context, event)
        depsgraph = context.evaluated_depsgraph_get()
        try:
            hit, loc, normal, index, obj, matrix = context.scene.ray_cast(depsgraph, ro, rd)
        except Exception:
            return None, None

        if hit:
            return obj, loc.copy()

        return None, None

    def _intersect_world_xy(self, context, event):
        ro, rd = self._ray_from_mouse(context, event)
        den = rd.z
        if abs(den) < 1e-9:
            return ro + rd * 10.0
        return ro + rd * (-ro.z / den)

    def _mouse_point(self, context, event):
        mouse_xy = (event.mouse_region_x, event.mouse_region_y)
        self.current_snap = self.snap_engine.find_nearest(context, mouse_xy)
        if self.current_snap:
            return self.current_snap.world.copy()

        obj, loc = self._ray_cast_scene(context, event)
        if loc is not None:
            return loc

        return self._intersect_world_xy(context, event)

    def _ensure_obj(self, context):
        if self.obj and self.obj.name in bpy.data.objects:
            return self.obj

        mesh = bpy.data.meshes.new("SU_Snap_Line_Mesh")
        obj = bpy.data.objects.new("SU_Snap_Line", mesh)
        context.collection.objects.link(obj)

        self.obj = obj
        return obj

    def _center_origin(self, obj):
        if not obj or obj.type != "MESH" or not obj.data.vertices:
            return

        old = obj.matrix_world.copy()
        pts = [old @ v.co for v in obj.data.vertices]

        mn = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
        mx = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
        center = (mn + mx) * 0.5

        new = old.copy()
        new.translation = center
        inv = new.inverted()

        for v in obj.data.vertices:
            v.co = inv @ (old @ v.co)

        obj.matrix_world = new
        obj.data.update()

    def _append_segment(self, context, p0, p1):
        if (p1 - p0).length < MIN_LENGTH:
            return False

        obj = self._ensure_obj(context)
        bm = bmesh.new()
        bm.from_mesh(obj.data)

        try:
            inv = obj.matrix_world.inverted()
            v0 = bm.verts.new(inv @ p0)
            v1 = bm.verts.new(inv @ p1)
            bm.verts.ensure_lookup_table()

            e = None
            try:
                e = bm.edges.new((v0, v1))
            except ValueError:
                pass

            bm.verts.ensure_lookup_table()
            bm.edges.ensure_lookup_table()

            v0_index = v0.index
            v1_index = v1.index
            e_index = e.index if e else -1

            bm.to_mesh(obj.data)
            obj.data.update()

            self.created_indices.append((v0_index, v1_index, e_index))

            try:
                bpy.ops.object.select_all(action='DESELECT')
                obj.select_set(True)
                context.view_layer.objects.active = obj
            except Exception:
                pass

            return True

        except Exception as e:
            print(f"[SU SnapLine V3] append segment failed: {e}")
            return False
        finally:
            bm.free()

    def _remove_last_segment(self):
        if not self.obj or not self.created_indices:
            return False

        v0_idx, v1_idx, e_idx = self.created_indices.pop()

        bm = bmesh.new()
        bm.from_mesh(self.obj.data)

        try:
            bm.verts.ensure_lookup_table()
            bm.edges.ensure_lookup_table()

            geom = []

            if e_idx >= 0 and e_idx < len(bm.edges):
                geom.append(bm.edges[e_idx])

            for idx in sorted([v0_idx, v1_idx], reverse=True):
                if idx >= 0 and idx < len(bm.verts):
                    v = bm.verts[idx]
                    if v.is_valid:
                        geom.append(v)

            if geom:
                bmesh.ops.delete(bm, geom=geom, context='VERTS')

            bm.to_mesh(self.obj.data)
            self.obj.data.update()
            return True

        except Exception as e:
            print(f"[SU SnapLine V3] remove last failed: {e}")
            return False
        finally:
            bm.free()

    def _fill_loop(self, context):
        if not self.obj or len(self.points) < 3:
            return False

        points = self.points[:]
        if (points[-1] - points[0]).length < MIN_LENGTH:
            points = points[:-1]

        if len(points) < 3:
            return False

        bm = bmesh.new()
        bm.from_mesh(self.obj.data)

        try:
            inv = self.obj.matrix_world.inverted()
            verts = [bm.verts.new(inv @ p) for p in points]
            bm.verts.ensure_lookup_table()

            for i in range(len(verts)):
                try:
                    bm.edges.new((verts[i], verts[(i + 1) % len(verts)]))
                except ValueError:
                    pass

            try:
                face = bm.faces.new(verts)
            except ValueError:
                face = bm.faces.new(list(reversed(verts)))

            bm.normal_update()
            try:
                bmesh.ops.recalc_face_normals(bm, faces=[face])
            except Exception:
                pass

            bm.to_mesh(self.obj.data)
            self.obj.data.update()

            return True
        except Exception as e:
            print(f"[SU SnapLine V3] fill loop failed: {e}")
            return False
        finally:
            bm.free()

    def _update_preview(self, context, event):
        p = self._mouse_point(context, event)
        self.close_snap_active = False

        if len(self.points) >= 2:
            if (p - self.points[0]).length <= SNAP_CLOSE_DISTANCE:
                p = self.points[0].copy()
                self.close_snap_active = True

        self.preview_point = p
        return p

    def _finish_chain(self, context):
        if self.obj:
            self._center_origin(self.obj)
            try:
                bpy.ops.object.select_all(action='DESELECT')
                self.obj.select_set(True)
                context.view_layer.objects.active = self.obj
                bpy.ops.ed.undo_push(message="SU Snap Line V3")
            except Exception:
                pass

        self.obj = None
        self.points = []
        self.created_indices = []
        self.preview_point = None
        self.close_snap_active = False
        context.workspace.status_text_set("吸附画线 V3：点击起点")

    def _add_point(self, context, event):
        p = self._update_preview(context, event)

        if not self.points:
            self.points.append(p.copy())
            context.workspace.status_text_set("吸附画线 V3：点击下一点")
            return True

        if self.close_snap_active and len(self.points) >= 3:
            self._append_segment(context, self.points[-1], self.points[0])
            self.points.append(self.points[0].copy())
            self._fill_loop(context)
            self._finish_chain(context)
            return True

        if (p - self.points[-1]).length >= MIN_LENGTH:
            if self._append_segment(context, self.points[-1], p):
                self.points.append(p.copy())

        return True

    def _undo_last(self, context):
        if len(self.points) <= 1:
            self.points = []
            self._finish_chain(context)
            return True

        self.points.pop()
        self._remove_last_segment()
        context.workspace.status_text_set("吸附画线 V3：已撤销上一段")
        return True

    def on_modal(self, context, event):
        if event.value == "PRESS" and event.type == "BACK_SPACE":
            self._undo_last(context)
            self._redraw(context)
            return {'RUNNING_MODAL'}

        if event.value == "PRESS" and event.type in {"RET", "NUMPAD_ENTER"}:
            self._finish_chain(context)
            self._redraw(context)
            return {'RUNNING_MODAL'}

        if event.type == "MOUSEMOVE":
            self._update_preview(context, event)
            self._redraw(context)
            return {'RUNNING_MODAL'}

        return {'RUNNING_MODAL'}

    def on_confirm(self, context, event):
        self._add_point(context, event)
        self._redraw(context)
        return False

    def _draw_cross(self, p, size=0.07, color=(0.2, 1.0, 0.2, 1.0), width=3.0):
        self.renderer.draw_2d_lines([p + Vector((-size, 0, 0)), p + Vector((size, 0, 0))], color=color, line_width=width)
        self.renderer.draw_2d_lines([p + Vector((0, -size, 0)), p + Vector((0, size, 0))], color=color, line_width=width)
        self.renderer.draw_2d_lines([p + Vector((0, 0, -size)), p + Vector((0, 0, size))], color=color, line_width=width)

    def draw_overlay_3d(self, context):
        if not hasattr(self, "renderer"):
            return

        if len(self.points) >= 2:
            self.renderer.draw_2d_lines(self.points, color=(1.0, 0.85, 0.1, 1.0), line_width=3.0)

        if self.points and self.preview_point is not None:
            color = (0.2, 1.0, 0.2, 1.0) if self.close_snap_active else (0.15, 1.0, 1.0, 1.0)
            self.renderer.draw_2d_lines([self.points[-1], self.preview_point], color=color, line_width=3.5)

        if self.current_snap:
            self._draw_cross(self.current_snap.world, color=(0.2, 1.0, 0.2, 1.0), width=4.0)

        if self.points:
            self._draw_cross(self.points[0], color=(0.2, 1.0, 0.2, 1.0), width=4.0 if self.close_snap_active else 2.5)

    def draw_overlay_2d(self, context):
        if not hasattr(self, "renderer"):
            return

        text = "吸附画线 V3 | 点击画线 | Backspace撤销上一段 | Enter结束"
        if self.close_snap_active:
            text += " | 已吸附首点，点击闭合封面"
        elif self.current_snap:
            text += f" | {self.current_snap.display_label()}"

        self.renderer.draw_text(text, x=40, y=40, font_size=22, color=(1.0, 1.0, 0.0, 1.0))


def register():
    bpy.utils.register_class(SUSnapLineTool)


def unregister():
    bpy.utils.unregister_class(SUSnapLineTool)
