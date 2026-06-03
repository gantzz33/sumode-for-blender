# su_modeling_mode/tools/batch_pushpull_tool.py
# -*- coding: utf-8 -*-
"""Standalone Batch Push/Pull Tool.

This operator deliberately does not inherit from SUPushPullTool.  Blender keeps
RNA operator classes by Python class object, so registering a second operator as
a subclass of an already-registered operator can destabilize activation of the
original Push/Pull tool.
"""

import bpy
import bmesh
from mathutils import Vector
from bpy_extras import view3d_utils
from bpy_extras.view3d_utils import location_3d_to_region_2d

from .base_tool import SUBaseTool
from ..core.numeric_input import NumericInput
from ..core.overlay_renderer import GhostRenderer
from ..core.hud import draw_hud, draw_hint, draw_mouse_hint
try:
    from ..preferences import format_length_value
except Exception:
    format_length_value = None
try:
    from ..core import interaction_logger
except Exception:
    interaction_logger = None


MIN_DISTANCE = 0.0005
COPY_MODE_KEY = "su_pushpull_copy_mode"
CTRL_TOGGLE_EVENTS = {"LEFT_CTRL", "RIGHT_CTRL", "CTRL"}


class SUBatchPushPullTool(SUBaseTool):
    bl_idname = "su_mode.batch_pushpull_tool"
    bl_label = "SU Batch Push/Pull Tool"

    def on_invoke(self, context, event):
        self.renderer = GhostRenderer()
        self.num_input = NumericInput()
        self.clicks = 0
        self.mouse_x = int(getattr(event, "mouse_region_x", 40))
        self.mouse_y = int(getattr(event, "mouse_region_y", 80))
        self.batch_face_items = []
        self.batch_face_count = 0
        self.start_center = None
        self.start_normal_world = Vector((0.0, 0.0, 1.0))
        self.start_mouse_region = None
        self.start_axis_screen = None
        self.current_distance = 0.0
        self.final_distance = 0.0
        try:
            self.ctrl_copy_toggled = bool(context.window_manager.get(COPY_MODE_KEY, False))
        except Exception:
            self.ctrl_copy_toggled = False
        self.ctrl_copy_mode = bool(self.ctrl_copy_toggled)
        self._log(context, "invoke", {"selected_faces": 0})
        context.workspace.status_text_set("批量推拉：先选择面，然后点击拖动确定距离")
        self._tag_redraw(context)
        return True

    def _log(self, context, action, data=None):
        if interaction_logger is None:
            return
        payload = dict(data or {})
        try:
            payload.update({
                "clicks": self.clicks,
                "face_count": self.batch_face_count,
                "distance": self._get_final_distance() if self.clicks == 1 else None,
                "ctrl_copy_mode": bool(self.ctrl_copy_mode),
            })
        except Exception:
            pass
        try:
            interaction_logger.log(context, "batch_pushpull_tool", action, payload)
        except Exception:
            pass

    def _remember_mouse(self, event):
        try:
            self.mouse_x = int(getattr(event, "mouse_region_x", self.mouse_x))
            self.mouse_y = int(getattr(event, "mouse_region_y", self.mouse_y))
        except Exception:
            pass

    def _tag_redraw(self, context):
        try:
            if context.area:
                context.area.tag_redraw()
                return
        except Exception:
            pass
        try:
            for area in context.screen.areas:
                if area.type == "VIEW_3D":
                    area.tag_redraw()
        except Exception:
            pass

    def _safe_normal(self, normal):
        if normal is None:
            return Vector((0.0, 0.0, 1.0))
        try:
            if normal.length > 1.0e-9:
                return normal.normalized()
        except Exception:
            pass
        return Vector((0.0, 0.0, 1.0))

    def _face_normal_world(self, obj, face_index):
        try:
            mesh = obj.data
            return self._safe_normal(obj.matrix_world.to_3x3() @ mesh.polygons[face_index].normal)
        except Exception:
            return Vector((0.0, 0.0, 1.0))

    def _face_vertices_world(self, obj, face_index):
        try:
            mesh = obj.data
            poly = mesh.polygons[face_index]
            return [obj.matrix_world @ mesh.vertices[index].co for index in poly.vertices]
        except Exception:
            return []

    def _face_center_world(self, obj, face_index):
        pts = self._face_vertices_world(obj, face_index)
        if not pts:
            return None
        center = Vector((0.0, 0.0, 0.0))
        for point in pts:
            center += point
        return center / len(pts)

    def _ray_from_mouse(self, context, event):
        mouse = (event.mouse_region_x, event.mouse_region_y)
        origin = view3d_utils.region_2d_to_origin_3d(context.region, context.region_data, mouse)
        direction = view3d_utils.region_2d_to_vector_3d(context.region, context.region_data, mouse).normalized()
        return origin, direction

    def _ray_cast_face(self, context, event):
        try:
            origin, direction = self._ray_from_mouse(context, event)
            depsgraph = context.evaluated_depsgraph_get()
            hit, loc, _normal, index, obj, _matrix = context.scene.ray_cast(depsgraph, origin, direction)
            if hit and obj and obj.type == "MESH" and index >= 0:
                return obj, index, loc, self._face_normal_world(obj, index)
        except Exception:
            pass
        return None, -1, None, None

    def _selected_faces_for_object(self, obj):
        if not obj or getattr(obj, "type", None) != "MESH":
            return []
        mesh = obj.data

        try:
            if getattr(obj, "mode", "") == "EDIT":
                bm = bmesh.from_edit_mesh(mesh)
                bm.verts.ensure_lookup_table()
                bm.edges.ensure_lookup_table()
                bm.faces.ensure_lookup_table()
                selected_faces = [face.index for face in bm.faces if face.select and face.is_valid]
                if selected_faces:
                    return sorted(set(selected_faces))
                selected_verts = {vert for vert in bm.verts if vert.select}
                selected_edges = {edge for edge in bm.edges if edge.select}
                if selected_verts:
                    return sorted({face.index for face in bm.faces if face.is_valid and all(vert in selected_verts for vert in face.verts)})
                if selected_edges:
                    return sorted({face.index for face in bm.faces if face.is_valid and all(edge in selected_edges for edge in face.edges)})
        except Exception:
            pass

        try:
            explicit = bool(obj.get("su_explicit_element_selection", False))
        except Exception:
            explicit = False
        if explicit:
            try:
                selected_faces = [poly.index for poly in mesh.polygons if getattr(poly, "select", False)]
                if selected_faces:
                    return sorted(set(selected_faces))

                selected_verts = {vert.index for vert in mesh.vertices if getattr(vert, "select", False)}
                selected_edges = {edge.index for edge in mesh.edges if getattr(edge, "select", False)}
                if selected_verts:
                    return sorted({poly.index for poly in mesh.polygons if all(int(index) in selected_verts for index in poly.vertices)})
                if selected_edges:
                    edge_lookup = {}
                    for edge in mesh.edges:
                        key = tuple(sorted((int(edge.vertices[0]), int(edge.vertices[1]))))
                        edge_lookup[key] = int(edge.index)
                    result = []
                    for poly in mesh.polygons:
                        verts = list(poly.vertices)
                        keys = [
                            tuple(sorted((int(verts[index]), int(verts[(index + 1) % len(verts)]))))
                            for index in range(len(verts))
                        ]
                        if all(edge_lookup.get(key, -999) in selected_edges for key in keys):
                            result.append(poly.index)
                    return sorted(set(result))
            except Exception:
                pass

        try:
            if obj.select_get() and len(mesh.polygons) == 1:
                return [0]
        except Exception:
            pass
        return []

    def _collect_batch_selection(self, context, clicked_obj=None, clicked_face_index=-1):
        candidates = []
        try:
            for obj in context.selected_objects:
                if obj not in candidates:
                    candidates.append(obj)
            if clicked_obj is not None and clicked_obj not in candidates:
                candidates.insert(0, clicked_obj)
            if context.active_object is not None and context.active_object not in candidates:
                candidates.append(context.active_object)
        except Exception:
            pass

        items = []
        for obj in candidates:
            faces = self._selected_faces_for_object(obj)
            if obj is clicked_obj and clicked_face_index >= 0 and clicked_face_index not in faces:
                faces = [clicked_face_index] if not faces else faces
            if faces:
                items.append((obj, sorted(set(faces))))
        return items

    def _representative_face(self, clicked_obj=None, clicked_face_index=-1):
        if clicked_obj is not None and clicked_face_index >= 0:
            return clicked_obj, clicked_face_index
        for obj, faces in self.batch_face_items:
            if faces:
                return obj, faces[0]
        return None, -1

    def _screen_axis_for_normal(self, context, center, normal):
        try:
            p0 = location_3d_to_region_2d(context.region, context.region_data, center)
            p1 = location_3d_to_region_2d(context.region, context.region_data, center + normal.normalized())
            if p0 is None or p1 is None:
                return None
            axis = Vector((p1.x - p0.x, p1.y - p0.y))
            if axis.length < 1.0e-5:
                return None
            return axis.normalized()
        except Exception:
            return None

    def _screen_distance_hint(self, event):
        try:
            if self.start_mouse_region is None or self.start_axis_screen is None:
                return 0.0
            delta = Vector((event.mouse_region_x, event.mouse_region_y)) - self.start_mouse_region
            return delta.dot(self.start_axis_screen) / 100.0
        except Exception:
            return 0.0

    def _mouse_distance_along_normal(self, context, event):
        if self.start_center is None or self.start_normal_world is None:
            return 0.0

        try:
            ray_origin, ray_direction = self._ray_from_mouse(context, event)
            axis_origin = self.start_center
            axis_direction = self.start_normal_world.normalized()
        except Exception:
            return self._screen_distance_hint(event)

        w0 = axis_origin - ray_origin
        a = axis_direction.dot(axis_direction)
        b = axis_direction.dot(ray_direction)
        c = ray_direction.dot(ray_direction)
        d = axis_direction.dot(w0)
        e = ray_direction.dot(w0)
        denom = a * c - b * b
        screen_hint = self._screen_distance_hint(event)

        if abs(denom) < 1.0e-8:
            try:
                _obj, _face_index, loc, _normal = self._ray_cast_face(context, event)
                if loc is not None:
                    hit_dist = (loc - self.start_center).dot(axis_direction)
                    if abs(screen_hint) > abs(hit_dist):
                        return screen_hint
                    return hit_dist
            except Exception:
                pass
            return screen_hint

        distance = (b * e - c * d) / denom
        if abs(screen_hint) > MIN_DISTANCE:
            if abs(distance) < MIN_DISTANCE:
                return screen_hint
            if distance * screen_hint < 0.0:
                return abs(distance) if screen_hint > 0.0 else -abs(distance)
            if abs(distance) > max(10.0, abs(screen_hint) * 25.0):
                return screen_hint
        return distance

    def _numeric_distance(self):
        if not (self.num_input.is_active and self.num_input.buffer):
            return None
        try:
            return self.num_input.parse_length(bpy.context)
        except Exception:
            return None

    def _get_final_distance(self):
        numeric = self._numeric_distance()
        if numeric is not None:
            try:
                if numeric > 0 and self.current_distance < -MIN_DISTANCE:
                    return -numeric
            except Exception:
                pass
            return numeric
        return self.current_distance

    def _begin_batch_pushpull(self, context, event):
        clicked_obj, clicked_face_index, _loc, clicked_normal = self._ray_cast_face(context, event)
        self.batch_face_items = self._collect_batch_selection(context, clicked_obj, clicked_face_index)
        self.batch_face_count = sum(len(faces) for _obj, faces in self.batch_face_items)
        if not self.batch_face_items:
            try:
                self.report({"WARNING"}, "请先选择一个或多个面，再使用批量推拉")
            except Exception:
                pass
            context.workspace.status_text_set("批量推拉：请先选择一个或多个面")
            self._log(context, "begin_failed", {"reason": "no faces"})
            self._tag_redraw(context)
            return False

        obj, face_index = self._representative_face(clicked_obj, clicked_face_index)
        center = self._face_center_world(obj, face_index)
        normal = clicked_normal if clicked_normal is not None else self._face_normal_world(obj, face_index)
        self.start_center = center or Vector((0.0, 0.0, 0.0))
        self.start_normal_world = self._safe_normal(normal)
        self.start_mouse_region = Vector((event.mouse_region_x, event.mouse_region_y))
        self.start_axis_screen = self._screen_axis_for_normal(context, self.start_center, self.start_normal_world)
        self.current_distance = 0.0
        self.final_distance = 0.0
        self.ctrl_copy_mode = bool(self.ctrl_copy_toggled or getattr(event, "ctrl", False))
        self.clicks = 1
        context.workspace.status_text_set("批量推拉：移动鼠标预览 | 点击/Enter 确认 | 输入距离")
        self._log(context, "begin", {
            "face_count": int(self.batch_face_count),
            "clicked_obj": getattr(clicked_obj, "name", None),
            "clicked_face_index": int(clicked_face_index),
        })
        self._tag_redraw(context)
        return True

    def _execute_batch_pushpull(self, context):
        distance = self._get_final_distance()
        if abs(distance) < MIN_DISTANCE:
            return False
        try:
            from ..core.batch_pushpull_ops import push_pull_faces_batch
        except Exception as exc:
            print(f"[SU Batch PushPull] backend import failed: {exc}")
            return False

        ok = push_pull_faces_batch(
            context,
            self.batch_face_items,
            distance,
            self.start_normal_world,
            ctrl_copy=bool(self.ctrl_copy_mode),
            per_face_normals=True,
        )
        self._log(context, "execute", {
            "ok": bool(ok),
            "face_count": int(self.batch_face_count),
            "distance": float(distance),
        })
        if ok:
            print(f"[SU Batch PushPull] faces={self.batch_face_count} distance={distance:.6f} ctrl={self.ctrl_copy_mode}")
        return bool(ok)

    def on_modal(self, context, event):
        self._remember_mouse(event)
        if event.type in CTRL_TOGGLE_EVENTS and event.value == "PRESS":
            self.ctrl_copy_toggled = not bool(getattr(self, "ctrl_copy_toggled", False))
            self.ctrl_copy_mode = bool(self.ctrl_copy_toggled)
            try:
                context.window_manager[COPY_MODE_KEY] = bool(self.ctrl_copy_toggled)
            except Exception:
                pass
            self._tag_redraw(context)
            return {"RUNNING_MODAL"}

        if self.num_input.handle_event(event):
            self._tag_redraw(context)
            return {"RUNNING_MODAL"}

        if self.clicks == 1 and event.type == "MOUSEMOVE":
            self.current_distance = self._mouse_distance_along_normal(context, event)
            self._tag_redraw(context)
            return {"RUNNING_MODAL"}
        return {"RUNNING_MODAL"}

    def on_confirm(self, context, event):
        if self.clicks == 0:
            self._begin_batch_pushpull(context, event)
            return False
        if self.clicks == 1:
            ok = self._execute_batch_pushpull(context)
            if not ok:
                return False
            self.clicks = 0
            return True
        return False

    def on_cancel(self, context, event):
        self._log(context, "cancel")

    def on_cleanup(self, context):
        self._log(context, "cleanup")

    def _preview_faces(self):
        distance = self._get_final_distance()
        previews = []
        for obj, faces in self.batch_face_items:
            for face_index in faces:
                pts = self._face_vertices_world(obj, face_index)
                if len(pts) < 2:
                    continue
                normal = self._face_normal_world(obj, face_index)
                moved = [point + normal * distance for point in pts]
                previews.append((pts, moved))
        return previews

    def draw_overlay_3d(self, context):
        if not hasattr(self, "renderer"):
            return
        if self.clicks != 1:
            return
        try:
            for original, moved in self._preview_faces():
                self.renderer.draw_2d_lines(original, color=(1.0, 0.85, 0.1, 0.45), line_width=1.5)
                self.renderer.draw_2d_lines(moved, color=(0.2, 1.0, 0.85, 1.0), line_width=3.0)
                for a, b in zip(original, moved):
                    self.renderer.draw_2d_lines([a, b], color=(0.2, 1.0, 0.85, 0.35), line_width=1.0)
        except Exception:
            pass

    def draw_overlay_2d(self, context):
        if not hasattr(self, "renderer"):
            return
        try:
            distance = self._get_final_distance()
            if format_length_value is not None:
                dist_text = format_length_value(distance, context, precision=0)
            else:
                dist_text = f"{distance * 1000.0:.0f}mm"
            if self.num_input.is_active and self.num_input.buffer:
                dist_text = self.num_input.buffer
            mode = "Ctrl复制" if self.ctrl_copy_mode else "普通"
            draw_hud(self.renderer, "批量推拉", f"{self.batch_face_count} 面", dist_text, mode)
            draw_hint(self.renderer, "移动鼠标预览 | 输入距离后 Enter 确认 | Ctrl 切换复制")
            if self.num_input.is_active and self.num_input.buffer:
                draw_mouse_hint(self.renderer, f"输入: {self.num_input.buffer}", self.mouse_x, self.mouse_y)
            else:
                draw_mouse_hint(self.renderer, dist_text, self.mouse_x, self.mouse_y)
        except Exception:
            pass


def register():
    bpy.utils.register_class(SUBatchPushPullTool)


def unregister():
    bpy.utils.unregister_class(SUBatchPushPullTool)
