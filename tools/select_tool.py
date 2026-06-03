
# su_modeling_mode/tools/select_tool.py
# -*- coding: utf-8 -*-
"""
SU Select Tool

修复：
1. 双击立方体没有进入 Blender 编辑模式；
2. 不再依赖 event.value == "DOUBLE_CLICK"；
3. 自己实现双击检测：
   - 两次点击同一个对象；
   - 时间间隔 <= 0.45 秒；
   - 鼠标位置距离 <= 8px；
4. 对象模式：
   - 单击选择对象；
   - 双击对象进入 Blender 编辑模式；
5. Blender 编辑模式：
   - 单击选择点 / 线 / 面；
   - 框选可同时选择点 / 线 / 面；
   - 双击空白 或 ESC 退出编辑模式；
6. 编辑模式下选择优先级：点 > 线 > 面。
"""

import time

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
from ..core.hud import draw_hud
from ..core.gpu_compat import draw_polyline_2d


VERT_PICK_PX = 10.0
EDGE_PICK_PX = 12.0

DOUBLE_CLICK_TIME = 0.45
DOUBLE_CLICK_PX = 8.0
BOX_SELECT_THRESHOLD_PX = 6.0


class SUSelectTool(SUBaseTool):
    bl_idname = "su_mode.select_tool"
    bl_label = "SU Select Tool"

    def reset_tool(self, context):
        self.hit_obj = None
        self.hit_face_index = -1
        self.hit_vert_index = -1
        self.hit_edge_key = None

        self.hit_vert_world = None
        self.hit_edge_world = []
        self.hit_face_world = []

        self.hover_label = ""

        if not hasattr(self, "_box_select_pending"):
            self._box_select_pending = False
        if not hasattr(self, "_box_start"):
            self._box_start = None
        if not hasattr(self, "_box_end"):
            self._box_end = None

        if not hasattr(self, "_last_click_time"):
            self._last_click_time = 0.0
        if not hasattr(self, "_last_click_mouse"):
            self._last_click_mouse = None
        if not hasattr(self, "_last_click_obj_name"):
            self._last_click_obj_name = ""

        self._update_status(context)

    def on_invoke(self, context, event):
        self.renderer = GhostRenderer()

        self._last_click_time = 0.0
        self._last_click_mouse = None
        self._last_click_obj_name = ""
        self._box_select_pending = False
        self._box_start = None
        self._box_end = None

        self.reset_tool(context)
        return True

    # ------------------------------------------------------------------
    # Double click detection
    # ------------------------------------------------------------------

    def _is_manual_double_click(self, event, obj=None, allow_blank=False):
        now = time.monotonic()
        mouse = Vector((event.mouse_region_x, event.mouse_region_y))

        obj_name = obj.name if obj else ""

        if self._last_click_mouse is None:
            self._last_click_time = now
            self._last_click_mouse = mouse
            self._last_click_obj_name = obj_name
            return False

        dt = now - self._last_click_time
        dist = (mouse - self._last_click_mouse).length

        same_target = False
        if obj is not None:
            same_target = (obj_name == self._last_click_obj_name and obj_name != "")
        elif allow_blank:
            same_target = (self._last_click_obj_name == "")

        is_double = (
            dt <= DOUBLE_CLICK_TIME
            and dist <= DOUBLE_CLICK_PX
            and same_target
        )

        self._last_click_time = now
        self._last_click_mouse = mouse
        self._last_click_obj_name = obj_name

        return is_double

    # ------------------------------------------------------------------
    # Mode helpers
    # ------------------------------------------------------------------

    def _is_edit_mode(self, context):
        obj = context.active_object
        return bool(obj and obj.type == "MESH" and obj.mode == "EDIT")

    def _enter_edit_mode(self, context, obj):
        if not obj or obj.type != "MESH":
            return False

        try:
            if context.active_object and context.active_object.mode != "OBJECT":
                bpy.ops.object.mode_set(mode="OBJECT")

            bpy.ops.object.select_all(action='DESELECT')
            obj.select_set(True)
            context.view_layer.objects.active = obj

            # 强制进入 Blender 编辑模式
            bpy.ops.object.mode_set(mode="EDIT")

            # 进入编辑模式后启用点/线/面混合选择，框选可以同时选中三类元素。
            try:
                context.tool_settings.mesh_select_mode = (True, True, True)
            except Exception:
                try:
                    bpy.ops.mesh.select_mode(type="VERT", action="ENABLE")
                    bpy.ops.mesh.select_mode(type="EDGE", action="ENABLE")
                    bpy.ops.mesh.select_mode(type="FACE", action="ENABLE")
                except Exception:
                    pass

            context.workspace.status_text_set("Blender 编辑模式：单击/框选 点/线/面 | 双击空白或 ESC 退出")
            print(f"[SU Select] enter Blender edit mode: {obj.name}")
            return True

        except Exception as e:
            print(f"[SU Select] enter edit mode failed: {e}")
            return False

    def _exit_edit_mode(self, context):
        try:
            if context.active_object and context.active_object.mode == "EDIT":
                bpy.ops.object.mode_set(mode="OBJECT")

            context.workspace.status_text_set("对象模式：单击选对象 | 拖拽框选 | 双击对象进入编辑模式")
            print("[SU Select] exit Blender edit mode")
            return True

        except Exception as e:
            print(f"[SU Select] exit edit mode failed: {e}")
            return False

    def _update_status(self, context):
        if self._is_edit_mode(context):
            context.workspace.status_text_set("Blender 编辑模式：单击/框选 点/线/面 | 双击空白或 ESC 退出")
        else:
            context.workspace.status_text_set("选择工具：单击选对象 | 拖拽框选 | 双击对象进入 Blender 编辑模式")

    # ------------------------------------------------------------------
    # Screen / ray helpers
    # ------------------------------------------------------------------

    def _mouse_2d(self, event):
        return Vector((event.mouse_region_x, event.mouse_region_y))

    def _world_to_screen(self, context, p_world):
        p2 = location_3d_to_region_2d(context.region, context.region_data, p_world)
        if p2 is None:
            return None
        return Vector((p2.x, p2.y))

    def _screen_dist_to_segment_2d(self, p, a, b):
        ab = b - a
        if ab.length < 1e-9:
            return (p - a).length, 0.0

        t = max(0.0, min(1.0, (p - a).dot(ab) / ab.dot(ab)))
        c = a + ab * t
        return (p - c).length, t

    def _screen_dist_to_segment(self, context, event, a_world, b_world):
        p = self._mouse_2d(event)
        a = self._world_to_screen(context, a_world)
        b = self._world_to_screen(context, b_world)

        if a is None or b is None:
            return 1e9, 0.0

        return self._screen_dist_to_segment_2d(p, a, b)

    def _ray_from_mouse(self, context, event):
        mouse = (event.mouse_region_x, event.mouse_region_y)
        ro = region_2d_to_origin_3d(context.region, context.region_data, mouse)
        rd = region_2d_to_vector_3d(context.region, context.region_data, mouse).normalized()
        return ro, rd

    def _ray_cast_face(self, context, event):
        depsgraph = context.evaluated_depsgraph_get()
        ro, rd = self._ray_from_mouse(context, event)
        hit, loc, normal, index, obj, matrix = context.scene.ray_cast(depsgraph, ro, rd)

        if hit and obj and obj.type == "MESH" and index >= 0:
            return obj, index, loc, matrix

        return None, -1, None, None

    # ------------------------------------------------------------------
    # Object mode hover / select
    # ------------------------------------------------------------------

    def _find_nearest_visible_edge_object_mode(self, context, event):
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
                if len(edge.vertices) != 2:
                    continue

                v1_idx, v2_idx = edge.vertices
                if v1_idx >= len(mesh.vertices) or v2_idx >= len(mesh.vertices):
                    continue

                a = mw @ mesh.vertices[v1_idx].co
                b = mw @ mesh.vertices[v2_idx].co

                d, t = self._screen_dist_to_segment(context, event, a, b)
                if d < best_dist:
                    best_dist = d
                    best_obj = obj
                    best_key = tuple(sorted((v1_idx, v2_idx)))
                    best_world = [a, b]

        return best_obj, best_key, best_world, best_dist

    def _update_hover_object_mode(self, context, event):
        self.hit_obj = None
        self.hit_face_index = -1
        self.hit_vert_index = -1
        self.hit_edge_key = None

        self.hit_vert_world = None
        self.hit_edge_world = []
        self.hit_face_world = []

        self.hover_label = ""

        obj, face_index, loc, matrix = self._ray_cast_face(context, event)

        if obj:
            self.hit_obj = obj
            self.hit_face_index = face_index
            self.hover_label = "对象"
            return

        edge_obj, edge_key, edge_world, edge_dist = self._find_nearest_visible_edge_object_mode(context, event)
        if edge_obj:
            self.hit_obj = edge_obj
            self.hit_edge_key = edge_key
            self.hit_edge_world = edge_world
            self.hover_label = "对象"

    def _select_object(self, context, obj, additive=False):
        if obj is None:
            if not additive:
                bpy.ops.object.select_all(action='DESELECT')
            return

        if context.active_object and context.active_object.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")

        if not additive:
            bpy.ops.object.select_all(action='DESELECT')
            obj.select_set(True)
        else:
            obj.select_set(not obj.select_get())

        context.view_layer.objects.active = obj

    # ------------------------------------------------------------------
    # Edit mode hover / select
    # ------------------------------------------------------------------

    def _edit_bmesh(self, context):
        obj = context.active_object
        if not obj or obj.type != "MESH" or obj.mode != "EDIT":
            return None, None

        bm = bmesh.from_edit_mesh(obj.data)
        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        bm.faces.ensure_lookup_table()
        return obj, bm

    def _find_nearest_edit_vertex(self, context, event, obj, bm):
        mouse = self._mouse_2d(event)
        mw = obj.matrix_world

        best_vert = None
        best_world = None
        best_dist = VERT_PICK_PX

        for v in bm.verts:
            p_world = mw @ v.co
            p2 = self._world_to_screen(context, p_world)
            if p2 is None:
                continue

            dist = (mouse - p2).length
            if dist < best_dist:
                best_dist = dist
                best_vert = v
                best_world = p_world

        return best_vert, best_world, best_dist

    def _find_nearest_edit_edge(self, context, event, obj, bm):
        mw = obj.matrix_world

        best_edge = None
        best_world = []
        best_dist = EDGE_PICK_PX

        for e in bm.edges:
            if len(e.verts) != 2:
                continue

            a = mw @ e.verts[0].co
            b = mw @ e.verts[1].co
            dist, t = self._screen_dist_to_segment(context, event, a, b)

            if dist < best_dist:
                best_dist = dist
                best_edge = e
                best_world = [a, b]

        return best_edge, best_world, best_dist

    def _find_hit_edit_face(self, context, event, obj, bm):
        hit_obj, face_index, loc, matrix = self._ray_cast_face(context, event)

        if hit_obj != obj or face_index < 0 or face_index >= len(bm.faces):
            return None, []

        face = bm.faces[face_index]
        pts = [obj.matrix_world @ v.co for v in face.verts]
        return face, pts

    def _update_hover_edit_mode(self, context, event):
        self.hit_obj = None
        self.hit_face_index = -1
        self.hit_vert_index = -1
        self.hit_edge_key = None

        self.hit_vert_world = None
        self.hit_edge_world = []
        self.hit_face_world = []

        self.hover_label = ""

        obj, bm = self._edit_bmesh(context)
        if obj is None:
            return

        self.hit_obj = obj

        # 点
        v, v_world, v_dist = self._find_nearest_edit_vertex(context, event, obj, bm)
        if v is not None:
            self.hit_vert_index = v.index
            self.hit_vert_world = v_world
            self.hover_label = "点"
            return

        # 线
        e, e_world, e_dist = self._find_nearest_edit_edge(context, event, obj, bm)
        if e is not None:
            self.hit_edge_key = tuple(sorted((e.verts[0].index, e.verts[1].index)))
            self.hit_edge_world = e_world
            self.hover_label = "线"
            return

        # 面
        face, face_world = self._find_hit_edit_face(context, event, obj, bm)
        if face is not None:
            self.hit_face_index = face.index
            self.hit_face_world = face_world
            self.hover_label = "面"
            return

    def _clear_edit_selection(self, bm):
        for v in bm.verts:
            v.select = False
        for e in bm.edges:
            e.select = False
        for f in bm.faces:
            f.select = False

    def _mark_explicit_edit_selection(self, obj, face_count=0, edge_count=0, vert_count=0):
        """Remember that the SU Select tool made an element selection.

        Blender keeps mesh element selection flags around after leaving edit mode,
        and an object-level selection can make old polygon flags look like an
        intentional multi-face Push/Pull selection.  The Push/Pull tool uses this
        marker to distinguish a deliberate SU face/edge/vertex selection from a
        merely selected object.
        """
        if not obj:
            return
        try:
            obj["su_explicit_element_selection"] = True
            obj["su_explicit_face_count"] = int(face_count or 0)
            obj["su_explicit_edge_count"] = int(edge_count or 0)
            obj["su_explicit_vert_count"] = int(vert_count or 0)
        except Exception:
            pass

    def _clear_explicit_edit_selection_marker(self, obj):
        if not obj:
            return
        try:
            obj["su_explicit_element_selection"] = False
            obj["su_explicit_face_count"] = 0
            obj["su_explicit_edge_count"] = 0
            obj["su_explicit_vert_count"] = 0
        except Exception:
            pass

    def _select_edit_hit(self, context, event):
        obj, bm = self._edit_bmesh(context)
        if obj is None:
            return False

        additive = event.shift

        if not additive:
            self._clear_edit_selection(bm)

        selected = False

        if self.hit_vert_index >= 0 and self.hit_vert_index < len(bm.verts):
            try:
                bpy.ops.mesh.select_mode(type="VERT")
            except Exception:
                pass

            v = bm.verts[self.hit_vert_index]
            v.select = (not v.select) if additive else True
            selected = True

        elif self.hit_edge_key:
            try:
                bpy.ops.mesh.select_mode(type="EDGE")
            except Exception:
                pass

            v1_idx, v2_idx = self.hit_edge_key
            if v1_idx < len(bm.verts) and v2_idx < len(bm.verts):
                v1 = bm.verts[v1_idx]
                v2 = bm.verts[v2_idx]

                target_edge = None
                for e in v1.link_edges:
                    if v2 in e.verts:
                        target_edge = e
                        break

                if target_edge:
                    target_edge.select = (not target_edge.select) if additive else True
                    target_edge.verts[0].select = True
                    target_edge.verts[1].select = True
                    selected = True

        elif self.hit_face_index >= 0 and self.hit_face_index < len(bm.faces):
            try:
                bpy.ops.mesh.select_mode(type="FACE")
            except Exception:
                pass

            f = bm.faces[self.hit_face_index]
            f.select = (not f.select) if additive else True
            selected = True

        if selected:
            try:
                face_count = sum(1 for f in bm.faces if f.select)
                edge_count = sum(1 for e in bm.edges if e.select)
                vert_count = sum(1 for v in bm.verts if v.select)
                self._mark_explicit_edit_selection(obj, face_count, edge_count, vert_count)
            except Exception:
                self._mark_explicit_edit_selection(obj, 1 if self.hit_face_index >= 0 else 0, 1 if self.hit_edge_key else 0, 1 if self.hit_vert_index >= 0 else 0)
            bmesh.update_edit_mesh(obj.data, loop_triangles=False, destructive=False)
            print(f"[SU Select] edit selected: {self.hover_label}")
            return True

        if not additive:
            self._clear_explicit_edit_selection_marker(obj)
            bmesh.update_edit_mesh(obj.data, loop_triangles=False, destructive=False)

        return False


    # ------------------------------------------------------------------
    # Box select helpers
    # ------------------------------------------------------------------

    def _event_mouse(self, event):
        return Vector((float(event.mouse_region_x), float(event.mouse_region_y)))

    def _box_bounds(self):
        if self._box_start is None or self._box_end is None:
            return None
        x1, y1 = self._box_start.x, self._box_start.y
        x2, y2 = self._box_end.x, self._box_end.y
        return min(x1, x2), max(x1, x2), min(y1, y2), max(y1, y2)

    def _point_in_box(self, p2):
        bounds = self._box_bounds()
        if bounds is None or p2 is None:
            return False
        xmin, xmax, ymin, ymax = bounds
        return xmin <= p2.x <= xmax and ymin <= p2.y <= ymax

    def _box_drag_distance(self):
        if self._box_start is None or self._box_end is None:
            return 0.0
        return (self._box_end - self._box_start).length

    def _object_in_box(self, context, obj):
        try:
            pts = [obj.matrix_world @ Vector(corner) for corner in obj.bound_box]
            pts2 = [self._world_to_screen(context, p) for p in pts]
            pts2 = [p for p in pts2 if p is not None]
            if not pts2:
                return False
            # Any visible bounding-box corner inside the drag rectangle is a
            # predictable SketchUp-style crossing selection starter.  The
            # projected bbox center catches small objects whose corners fall
            # just outside a narrow drag box.
            if any(self._point_in_box(p) for p in pts2):
                return True
            c = sum(pts, Vector((0, 0, 0))) / len(pts)
            return self._point_in_box(self._world_to_screen(context, c))
        except Exception:
            return False

    def _box_select_objects(self, context, additive=False):
        if not additive:
            bpy.ops.object.select_all(action='DESELECT')

        selected = 0
        for obj in context.scene.objects:
            if not obj or obj.type != 'MESH':
                continue
            try:
                if not obj.visible_get():
                    continue
            except Exception:
                pass
            if self._object_in_box(context, obj):
                if additive:
                    obj.select_set(not obj.select_get())
                else:
                    obj.select_set(True)
                context.view_layer.objects.active = obj
                selected += 1

        print(f"[SU Select] box selected objects: {selected}")
        return selected > 0

    def _box_select_edit(self, context, additive=False):
        obj, bm = self._edit_bmesh(context)
        if obj is None:
            return False

        # 在 Blender 编辑模式中，SU 选择工具的框选应同时覆盖点 / 线 / 面，
        # 不再受当前 mesh_select_mode 只选点、只选边或只选面的限制。
        try:
            context.tool_settings.mesh_select_mode = (True, True, True)
        except Exception:
            pass

        if not additive:
            self._clear_edit_selection(bm)

        selected_v = selected_e = selected_f = 0
        mw = obj.matrix_world

        def _toggle_or_select(elem):
            try:
                elem.select = (not elem.select) if additive else True
            except Exception:
                pass

        # 1) 点：屏幕投影落入框内即选中。
        for v in bm.verts:
            p2 = self._world_to_screen(context, mw @ v.co)
            if self._point_in_box(p2):
                _toggle_or_select(v)
                selected_v += 1

        # 2) 线：任意端点、屏幕中点落入框内，或线段穿过框体即选中。
        for e in bm.edges:
            pts2 = [self._world_to_screen(context, mw @ v.co) for v in e.verts]
            pts2 = [p for p in pts2 if p is not None]
            if not pts2:
                continue

            cen_world = sum((mw @ v.co for v in e.verts), Vector((0, 0, 0))) / 2.0
            cen2 = self._world_to_screen(context, cen_world)

            hit = any(self._point_in_box(p) for p in pts2) or self._point_in_box(cen2)
            if (not hit) and len(pts2) == 2:
                hit = self._segment_crosses_box(pts2[0], pts2[1])

            if hit:
                _toggle_or_select(e)
                for v in e.verts:
                    v.select = True
                selected_e += 1

        # 3) 面：中心点、任意顶点落入框内，或任意边穿过框体即选中。
        for f in bm.faces:
            pts2 = [self._world_to_screen(context, mw @ v.co) for v in f.verts]
            pts2 = [p for p in pts2 if p is not None]
            if not pts2:
                continue

            cen_world = sum((mw @ v.co for v in f.verts), Vector((0, 0, 0))) / len(f.verts)
            cen2 = self._world_to_screen(context, cen_world)

            hit = self._point_in_box(cen2) or any(self._point_in_box(p) for p in pts2)
            if not hit and len(pts2) >= 2:
                for i, p0 in enumerate(pts2):
                    p1 = pts2[(i + 1) % len(pts2)]
                    if self._segment_crosses_box(p0, p1):
                        hit = True
                        break

            if hit:
                _toggle_or_select(f)
                for e in f.edges:
                    e.select = True
                for v in f.verts:
                    v.select = True
                selected_f += 1

        try:
            bm.select_flush_mode()
        except Exception:
            pass
        if selected_v or selected_e or selected_f:
            self._mark_explicit_edit_selection(obj, selected_f, selected_e, selected_v)
        else:
            self._clear_explicit_edit_selection_marker(obj)
        bmesh.update_edit_mesh(obj.data, loop_triangles=False, destructive=False)
        print(f"[SU Select] box selected edit verts={selected_v} edges={selected_e} faces={selected_f}")
        return bool(selected_v or selected_e or selected_f)

    def _segment_crosses_box(self, p0, p1):
        bounds = self._box_bounds()
        if bounds is None or p0 is None or p1 is None:
            return False
        xmin, xmax, ymin, ymax = bounds

        if self._point_in_box(p0) or self._point_in_box(p1):
            return True

        # 快速排除。
        if max(p0.x, p1.x) < xmin or min(p0.x, p1.x) > xmax:
            return False
        if max(p0.y, p1.y) < ymin or min(p0.y, p1.y) > ymax:
            return False

        def ccw(a, b, c):
            return (c.y - a.y) * (b.x - a.x) > (b.y - a.y) * (c.x - a.x)

        def seg_intersect(a, b, c, d):
            try:
                return ccw(a, c, d) != ccw(b, c, d) and ccw(a, b, c) != ccw(a, b, d)
            except Exception:
                return False

        corners = [
            Vector((xmin, ymin)), Vector((xmax, ymin)),
            Vector((xmax, ymax)), Vector((xmin, ymax)),
        ]
        rect_edges = [(corners[i], corners[(i + 1) % 4]) for i in range(4)]
        return any(seg_intersect(p0, p1, a, b) for a, b in rect_edges)

    def _commit_box_or_click(self, context, event):
        additive = bool(getattr(event, 'shift', False))
        dragged = self._box_drag_distance() >= BOX_SELECT_THRESHOLD_PX
        self._box_select_pending = False

        if dragged:
            if self._is_edit_mode(context):
                self._box_select_edit(context, additive=additive)
            else:
                self._box_select_objects(context, additive=additive)
            context.area.tag_redraw()
            return False

        self._commit_single_click(context, event)
        context.area.tag_redraw()
        return False

    def _commit_single_click(self, context, event):
        # Original single/double-click behavior, now committed on mouse release
        # so a left-drag can become a box selection instead of an immediate
        # blank click deselect.
        if self._is_edit_mode(context):
            self._update_hover_edit_mode(context, event)

            if self.hover_label == "":
                if self._is_manual_double_click(event, obj=None, allow_blank=True):
                    self._exit_edit_mode(context)
            else:
                self._select_edit_hit(context, event)

        else:
            self._update_hover_object_mode(context, event)

            if self.hit_obj:
                is_double = self._is_manual_double_click(event, obj=self.hit_obj, allow_blank=False)

                if is_double:
                    self._enter_edit_mode(context, self.hit_obj)
                else:
                    self._select_object(context, self.hit_obj, additive=event.shift)
            else:
                self._is_manual_double_click(event, obj=None, allow_blank=True)
                self._select_object(context, None, additive=event.shift)

        return False

    # ------------------------------------------------------------------
    # Delete
    # ------------------------------------------------------------------

    def _delete_selected_objects(self, context):
        objs = [o for o in context.selected_objects if o and o.type == "MESH"]
        if not objs:
            return False

        for obj in objs:
            bpy.data.objects.remove(obj, do_unlink=True)

        try:
            bpy.ops.ed.undo_push(message="SU Delete Objects")
        except Exception:
            pass

        print(f"[SU Select] deleted objects: {len(objs)}")
        return True

    def _delete_edit_selection(self, context):
        obj = context.active_object
        if not obj or obj.mode != "EDIT":
            return False

        try:
            mode = context.tool_settings.mesh_select_mode
            if mode[2]:
                bpy.ops.mesh.delete(type='FACE')
            elif mode[1]:
                bpy.ops.mesh.delete(type='EDGE')
            else:
                bpy.ops.mesh.delete(type='VERT')

            try:
                bpy.ops.ed.undo_push(message="SU Delete Edit Selection")
            except Exception:
                pass

            return True

        except Exception as e:
            print(f"[SU Select] edit delete failed: {e}")
            return False

    # ------------------------------------------------------------------
    # Modal
    # ------------------------------------------------------------------

    def on_modal(self, context, event):
        if event.type == "MOUSEMOVE":
            if self._box_select_pending:
                self._box_end = self._event_mouse(event)
            elif self._is_edit_mode(context):
                self._update_hover_edit_mode(context, event)
            else:
                self._update_hover_object_mode(context, event)

            context.area.tag_redraw()

        if event.type == "LEFTMOUSE" and event.value == "RELEASE" and self._box_select_pending:
            self._box_end = self._event_mouse(event)
            self._commit_box_or_click(context, event)
            self._box_start = None
            self._box_end = None
            return {'RUNNING_MODAL'}

        if event.type in {"DEL", "BACK_SPACE"} and event.value == "PRESS":
            if self._is_edit_mode(context):
                self._delete_edit_selection(context)
            else:
                self._delete_selected_objects(context)

            context.area.tag_redraw()
            return {'RUNNING_MODAL'}

        if event.type == "ESC" and event.value == "PRESS":
            if self._is_edit_mode(context):
                self._exit_edit_mode(context)
            else:
                bpy.ops.object.select_all(action='DESELECT')

            self._box_select_pending = False
            self._box_start = None
            self._box_end = None
            context.area.tag_redraw()
            return {'RUNNING_MODAL'}

        return {'RUNNING_MODAL'}

    def on_confirm(self, context, event):
        if event.type == "LEFTMOUSE":
            self._box_select_pending = True
            self._box_start = self._event_mouse(event)
            self._box_end = self._event_mouse(event)
            return False

        self._commit_single_click(context, event)
        context.area.tag_redraw()
        return False

    # ------------------------------------------------------------------
    # Draw
    # ------------------------------------------------------------------

    def _draw_object_bbox(self, context, obj, color, line_width=2.5):
        if not obj or obj.type != "MESH":
            return

        pts = [obj.matrix_world @ Vector(corner) for corner in obj.bound_box]
        edges = [
            (0, 1), (1, 2), (2, 3), (3, 0),
            (4, 5), (5, 6), (6, 7), (7, 4),
            (0, 4), (1, 5), (2, 6), (3, 7),
        ]

        for a, b in edges:
            self.renderer.draw_2d_lines(
                [pts[a], pts[b]],
                color=color,
                line_width=line_width
            )

    def _draw_vertex_cross(self, p, size=0.06, color=(0.1, 0.6, 1.0, 1.0)):
        self.renderer.draw_2d_lines(
            [p + Vector((-size, 0, 0)), p + Vector((size, 0, 0))],
            color=color,
            line_width=3.0
        )
        self.renderer.draw_2d_lines(
            [p + Vector((0, -size, 0)), p + Vector((0, size, 0))],
            color=color,
            line_width=3.0
        )

    def draw_overlay_3d(self, context):
        if not hasattr(self, "renderer"):
            return

        if self._is_edit_mode(context):
            if self.hit_vert_world is not None:
                self._draw_vertex_cross(self.hit_vert_world, size=0.08, color=(0.1, 0.6, 1.0, 1.0))

            elif self.hit_edge_world:
                self.renderer.draw_2d_lines(
                    self.hit_edge_world,
                    color=(0.1, 0.6, 1.0, 1.0),
                    line_width=4.0
                )

            elif self.hit_face_world:
                self.renderer.draw_2d_lines(
                    self.hit_face_world + [self.hit_face_world[0]],
                    color=(0.1, 0.6, 1.0, 1.0),
                    line_width=2.5
                )

        else:
            for obj in context.selected_objects:
                if obj and obj.type == "MESH":
                    self._draw_object_bbox(context, obj, color=(1.0, 0.6, 0.05, 1.0), line_width=3.0)

            if self.hit_obj:
                self._draw_object_bbox(context, self.hit_obj, color=(0.1, 0.6, 1.0, 1.0), line_width=2.0)

    def draw_overlay_2d(self, context):
        if not hasattr(self, "renderer"):
            return

        if self._is_edit_mode(context):
            obj = context.active_object
            name = obj.name if obj else "None"
            text = f"选择工具 | Blender编辑模式: {name}"
            if self.hover_label:
                text += f" | 悬停: {self.hover_label}"
            text += " | 框选点/线/面 | 双击空白/ESC退出"
        else:
            selected_count = len([o for o in context.selected_objects if o.type == "MESH"])
            text = f"选择工具 | 对象模式 | 已选对象: {selected_count}"
            if self.hover_label:
                text += f" | 悬停: {self.hover_label}"
            text += " | 拖拽框选 | 双击对象进入编辑"

        if self._box_select_pending and self._box_start is not None and self._box_end is not None:
            try:
                x1, x2, y1, y2 = self._box_bounds()
                verts = [(x1, y1), (x2, y1), (x2, y2), (x1, y2)]
                indices = [(0, 1), (1, 2), (2, 3), (3, 0)]
                draw_polyline_2d(verts, indices=indices, color=(0.1, 0.6, 1.0, 1.0), line_width=2.0)
            except Exception:
                pass

        draw_hud(self.renderer, text)


def register():
    bpy.utils.register_class(SUSelectTool)


def unregister():
    bpy.utils.unregister_class(SUSelectTool)
