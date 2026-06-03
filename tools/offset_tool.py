
# su_modeling_mode/tools/offset_tool.py
# -*- coding: utf-8 -*-
"""
SU Offset Tool

基于 当前版 修复：
1. 双击不能实现同数据连续偏移；
2. 当前版 的双击判断只在 stage == 0 生效；
3. 但第一次点击后工具已经进入 stage == 1，导致第二次点击被当作普通确认；
4. 当前版 增加 stage == 1 的“第二次点击重复判断”：
   - 第一次点击面后记录点击时间 / 鼠标位置 / 对象 / 面编号；
   - 第二次点击如果在 0.45 秒内、同一面、鼠标距离 <= 8px；
   - 直接使用上一次偏移距离执行偏移；
   - 方向仍由第二次点击时鼠标在面内/面外决定。

保留 当前版：
1. 连续偏移；
2. 双击重复上一次偏移；
3. Blender 编辑模式选中面偏移；
4. 鼠标在面内：内偏移；
5. 鼠标在面外：外偏移；
6. 输入正数：沿当前鼠标判断方向；
7. 输入负数：反向偏移；
8. 外偏移和内偏移均使用自建拓扑；
9. 支持对象模式和 Blender 编辑模式。
"""

import time

import bpy
import bmesh
from mathutils import Vector
from bpy_extras.view3d_utils import (
    region_2d_to_origin_3d,
    region_2d_to_vector_3d,
)

from .base_tool import SUBaseTool
from ..core.overlay_renderer import GhostRenderer
from ..core.numeric_input import NumericInput
from ..core.hud import draw_measurement_hud, HUD_DISTANCE_COLOR
try:
    from ..preferences import format_length_value
except Exception:
    format_length_value = None


MIN_OFFSET = 0.0005
DEFAULT_PREVIEW_OFFSET = 0.05
LAST_OFFSET_KEY = "su_offset_last_distance_m"

DOUBLE_CLICK_TIME = 0.45
DOUBLE_CLICK_PX = 8.0


class SUOffsetTool(SUBaseTool):
    bl_idname = "su_mode.offset_tool"
    bl_label = "SU Offset Tool"

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def reset_tool(self, context, keep_last=True):
        self.stage = 0  # 0 hover, 1 preview

        self.hit_obj = None
        self.hit_face_index = -1
        self.hit_location = None
        self.hit_face_world = []
        self.hit_normal_world = None

        self.target_obj = None
        self.target_face_index = -1
        self.target_face_world = []
        self.target_normal_world = None
        self.start_point = None

        # 目标面的 2D 坐标系统
        self.plane_origin = None
        self.plane_u = None
        self.plane_v = None
        self.plane_n = None
        self.poly2 = []

        # 参考边：点击开始时锁定最近边
        self.reference_edge_index = -1
        self.reference_edge_a2 = None
        self.reference_edge_b2 = None
        self.reference_edge_inward_sign = 1.0

        self.preview_offset = 0.0
        self.cursor_inside = True
        self.outset = False

        self.preview_loop_world = []
        self.hover_label = ""

        self.numeric_negative = False

        # stage 0 双击检测状态
        if not keep_last or not hasattr(self, "_last_click_time"):
            self._last_click_time = 0.0
            self._last_click_mouse = None
            self._last_click_obj_name = ""
            self._last_click_face_index = -1

        # stage 1 第二下点击检测状态：修复 当前版 双击失败的关键
        if not keep_last or not hasattr(self, "_begin_click_time"):
            self._begin_click_time = 0.0
            self._begin_click_mouse = None
            self._begin_click_obj_name = ""
            self._begin_click_face_index = -1

        # 上一次偏移距离
        if not hasattr(self, "last_offset_distance"):
            self.last_offset_distance = self._load_last_offset(context)

        if hasattr(self, "num_input"):
            self.num_input.buffer = ""
            self.num_input.is_active = False

        context.workspace.status_text_set(
            "偏移工具：面内=内偏移，面外=外偏移，双击重复上次距离"
        )

    def on_invoke(self, context, event):
        self.renderer = GhostRenderer()
        self.num_input = NumericInput()

        self.last_offset_distance = self._load_last_offset(context)
        self.reset_tool(context, keep_last=False)

        # 如果在编辑模式且已经有选中面，预先锁定第一个选中面
        self._try_prime_selected_edit_face(context)

        return True

    # ------------------------------------------------------------------
    # Persistent state
    # ------------------------------------------------------------------

    def _load_last_offset(self, context):
        try:
            value = float(context.window_manager.get(LAST_OFFSET_KEY, DEFAULT_PREVIEW_OFFSET))
            if abs(value) >= MIN_OFFSET:
                return abs(value)
        except Exception:
            pass
        return DEFAULT_PREVIEW_OFFSET

    def _save_last_offset(self, context, distance):
        try:
            context.window_manager[LAST_OFFSET_KEY] = float(abs(distance))
        except Exception:
            pass
        self.last_offset_distance = abs(distance)

    # ------------------------------------------------------------------
    # Double click
    # ------------------------------------------------------------------

    def _is_manual_double_click(self, event, obj, face_index):
        """
        stage == 0 使用：
        连续两次 stage0 点击同一面时，直接重复上次偏移。
        """
        now = time.monotonic()
        mouse = Vector((event.mouse_region_x, event.mouse_region_y))
        obj_name = obj.name if obj else ""

        if self._last_click_mouse is None:
            self._last_click_time = now
            self._last_click_mouse = mouse
            self._last_click_obj_name = obj_name
            self._last_click_face_index = face_index
            return False

        dt = now - self._last_click_time
        dist = (mouse - self._last_click_mouse).length

        same_target = (
            obj_name == self._last_click_obj_name
            and obj_name != ""
            and int(face_index) == int(self._last_click_face_index)
        )

        is_double = (
            dt <= DOUBLE_CLICK_TIME
            and dist <= DOUBLE_CLICK_PX
            and same_target
        )

        self._last_click_time = now
        self._last_click_mouse = mouse
        self._last_click_obj_name = obj_name
        self._last_click_face_index = face_index

        return is_double

    def _record_begin_click(self, event):
        """
        第一次点击进入 stage 1 时记录，用于第二下点击识别双击重复。
        """
        self._begin_click_time = time.monotonic()
        self._begin_click_mouse = Vector((event.mouse_region_x, event.mouse_region_y))
        self._begin_click_obj_name = self.target_obj.name if self.target_obj else ""
        self._begin_click_face_index = int(self.target_face_index)

    def _is_stage1_second_click_repeat(self, event):
        """
        stage == 1 使用：
        第二次点击如果仍然很快、同一面、鼠标几乎没动，
        认为这是“双击重复上次偏移”，而不是普通确认当前预览。
        """
        if self._begin_click_mouse is None:
            return False

        if not self.target_obj or self.target_face_index < 0:
            return False

        now = time.monotonic()
        mouse = Vector((event.mouse_region_x, event.mouse_region_y))

        dt = now - self._begin_click_time
        dist = (mouse - self._begin_click_mouse).length

        same_target = (
            self._begin_click_obj_name == self.target_obj.name
            and int(self._begin_click_face_index) == int(self.target_face_index)
        )

        return (
            dt <= DOUBLE_CLICK_TIME
            and dist <= DOUBLE_CLICK_PX
            and same_target
        )

    # ------------------------------------------------------------------
    # Mode helpers
    # ------------------------------------------------------------------

    def _is_edit_mode(self, context):
        obj = context.active_object
        return bool(obj and obj.type == "MESH" and obj.mode == "EDIT")

    # ------------------------------------------------------------------
    # Basic geometry
    # ------------------------------------------------------------------

    def _safe_normal(self, v):
        if v is None or v.length < 1e-9:
            return Vector((0, 0, 1))
        return v.normalized()

    def _face_world_vertices(self, obj, face_index):
        if not obj or obj.type != "MESH":
            return []

        mesh = obj.data
        if face_index < 0 or face_index >= len(mesh.polygons):
            return []

        poly = mesh.polygons[face_index]
        return [obj.matrix_world @ mesh.vertices[i].co for i in poly.vertices]

    def _edit_face_world_vertices(self, obj, bm_face):
        if not obj or not bm_face:
            return []
        return [obj.matrix_world @ v.co for v in bm_face.verts]

    def _face_center(self, pts):
        if not pts:
            return Vector((0, 0, 0))
        return sum(pts, Vector((0, 0, 0))) / len(pts)

    def _face_normal_world(self, obj, face_index):
        if not obj or obj.type != "MESH":
            return Vector((0, 0, 1))

        mesh = obj.data
        if face_index < 0 or face_index >= len(mesh.polygons):
            return Vector((0, 0, 1))

        return self._safe_normal(obj.matrix_world.to_3x3() @ mesh.polygons[face_index].normal)

    def _edit_face_normal_world(self, obj, bm_face):
        if not obj or not bm_face:
            return Vector((0, 0, 1))
        return self._safe_normal(obj.matrix_world.to_3x3() @ bm_face.normal)

    def _make_basis(self, normal):
        n = self._safe_normal(normal)
        ref = Vector((0, 0, 1))
        if abs(n.dot(ref)) > 0.95:
            ref = Vector((1, 0, 0))

        u = ref.cross(n).normalized()
        v = n.cross(u).normalized()
        return u, v, n

    def _setup_face_plane(self, pts, normal):
        if not pts:
            return False

        self.plane_origin = self._face_center(pts)
        self.plane_u, self.plane_v, self.plane_n = self._make_basis(normal)

        self.poly2 = []
        for p in pts:
            d = p - self.plane_origin
            self.poly2.append(Vector((d.dot(self.plane_u), d.dot(self.plane_v))))

        return len(self.poly2) >= 3

    def _world_to_face_2d(self, p):
        if self.plane_origin is None or self.plane_u is None or self.plane_v is None:
            return Vector((0, 0))

        d = p - self.plane_origin
        return Vector((d.dot(self.plane_u), d.dot(self.plane_v)))

    def _face_2d_to_world(self, p2):
        return self.plane_origin + self.plane_u * p2.x + self.plane_v * p2.y

    def _polygon_signed_area_2d(self, pts2):
        if len(pts2) < 3:
            return 0.0

        s = 0.0
        for i, p in enumerate(pts2):
            q = pts2[(i + 1) % len(pts2)]
            s += p.x * q.y - q.x * p.y
        return s * 0.5

    def _point_in_polygon_2d(self, p, poly):
        """
        Ray casting 判断点是否在多边形内部。
        边界附近也视为内部，避免方向闪烁。
        """
        if len(poly) < 3:
            return False

        for i in range(len(poly)):
            a = poly[i]
            b = poly[(i + 1) % len(poly)]
            d, t, c = self._point_segment_distance_2d(p, a, b)
            if d < 1e-5:
                return True

        inside = False
        j = len(poly) - 1

        for i in range(len(poly)):
            pi = poly[i]
            pj = poly[j]

            if ((pi.y > p.y) != (pj.y > p.y)):
                denom = (pj.y - pi.y)
                if abs(denom) < 1e-12:
                    j = i
                    continue
                x_intersect = (pj.x - pi.x) * (p.y - pi.y) / denom + pi.x
                if p.x < x_intersect:
                    inside = not inside

            j = i

        return inside

    def _point_segment_distance_2d(self, p, a, b):
        ab = b - a
        if ab.length < 1e-9:
            return (p - a).length, 0.0, a

        t = max(0.0, min(1.0, (p - a).dot(ab) / ab.dot(ab)))
        c = a + ab * t
        return (p - c).length, t, c

    def _line_signed_distance_2d(self, p, a, b):
        """
        点到有向线 AB 的有符号距离。
        左侧为正，右侧为负。
        """
        ab = b - a
        if ab.length < 1e-9:
            return 0.0

        abn = ab.normalized()
        left = Vector((-abn.y, abn.x))
        return (p - a).dot(left)

    def _find_reference_edge_from_point(self, p_world):
        """
        根据点击点找到最近参考边。
        同时记录该边的“内侧方向”符号。
        """
        if not self.poly2 or len(self.poly2) < 3:
            self.reference_edge_index = -1
            return False

        p2 = self._world_to_face_2d(p_world)
        best = None

        for i in range(len(self.poly2)):
            a = self.poly2[i]
            b = self.poly2[(i + 1) % len(self.poly2)]
            d, t, c = self._point_segment_distance_2d(p2, a, b)

            if best is None or d < best[0]:
                best = (d, i, a, b)

        if best is None:
            self.reference_edge_index = -1
            return False

        _, idx, a, b = best

        self.reference_edge_index = idx
        self.reference_edge_a2 = a.copy()
        self.reference_edge_b2 = b.copy()

        area = self._polygon_signed_area_2d(self.poly2)
        self.reference_edge_inward_sign = 1.0 if area > 0 else -1.0

        return True

    # ------------------------------------------------------------------
    # Offset polygon
    # ------------------------------------------------------------------

    def _offset_polygon_2d(self, pts2, distance, outward=False):
        """
        计算 2D 偏移多边形。
        distance 为正数。
        outward=False：内偏移；
        outward=True：外偏移。
        """
        if len(pts2) < 3:
            return []

        area = self._polygon_signed_area_2d(pts2)
        if abs(area) < 1e-9:
            return []

        ccw = area > 0

        # CCW：内侧为左；CW：内侧为右。
        inner_sign = 1.0 if ccw else -1.0
        sign = -inner_sign if outward else inner_sign

        offset_lines = []

        for i in range(len(pts2)):
            a = pts2[i]
            b = pts2[(i + 1) % len(pts2)]
            e = b - a

            if e.length < 1e-9:
                return []

            e = e.normalized()
            left = Vector((-e.y, e.x))
            move = left * (distance * sign)
            offset_lines.append((a + move, b + move))

        result2 = []

        for i in range(len(offset_lines)):
            p1, p2 = offset_lines[i - 1]
            p3, p4 = offset_lines[i]

            d1 = p2 - p1
            d2 = p4 - p3

            denom = d1.x * d2.y - d1.y * d2.x

            if abs(denom) < 1e-9:
                result2.append(p3)
                continue

            diff = p3 - p1
            t = (diff.x * d2.y - diff.y * d2.x) / denom
            x = p1 + d1 * t
            result2.append(x)

        return result2

    def _offset_polygon_world(self, pts_world, normal_world, distance, outward=False):
        if not self._setup_face_plane(pts_world, normal_world):
            return []

        off2 = self._offset_polygon_2d(self.poly2, distance, outward=outward)
        return [self._face_2d_to_world(p) for p in off2]

    # ------------------------------------------------------------------
    # Ray / picking
    # ------------------------------------------------------------------

    def _ray_from_mouse(self, context, event):
        mouse = (event.mouse_region_x, event.mouse_region_y)
        ro = region_2d_to_origin_3d(context.region, context.region_data, mouse)
        rd = region_2d_to_vector_3d(context.region, context.region_data, mouse).normalized()
        return ro, rd

    def _ray_cast_face(self, context, event):
        ro, rd = self._ray_from_mouse(context, event)
        depsgraph = context.evaluated_depsgraph_get()

        hit, loc, normal, index, obj, matrix = context.scene.ray_cast(depsgraph, ro, rd)

        if hit and obj and obj.type == "MESH" and index >= 0:
            return obj, index, loc, self._face_normal_world(obj, index)

        return None, -1, None, None

    def _project_mouse_to_target_plane(self, context, event):
        if self.plane_origin is None or self.plane_n is None:
            return None

        ro, rd = self._ray_from_mouse(context, event)
        den = rd.dot(self.plane_n)

        if abs(den) < 1e-8:
            return None

        t = (self.plane_origin - ro).dot(self.plane_n) / den
        return ro + rd * t

    def _update_hover(self, context, event):
        obj, face_index, loc, normal = self._ray_cast_face(context, event)

        self.hit_obj = obj
        self.hit_face_index = face_index
        self.hit_location = loc
        self.hit_normal_world = normal
        self.hit_face_world = self._face_world_vertices(obj, face_index) if obj else []

        self.hover_label = "面" if obj else ""

    # ------------------------------------------------------------------
    # Edit mode selected face priming
    # ------------------------------------------------------------------

    def _try_prime_selected_edit_face(self, context):
        """
        如果用户已经在 Blender 编辑模式选中了面，则工具启动后可直接 Enter/点击偏移第一个选中面。
        """
        if not self._is_edit_mode(context):
            return False

        obj = context.active_object
        if not obj or obj.type != "MESH":
            return False

        try:
            bm = bmesh.from_edit_mesh(obj.data)
            bm.faces.ensure_lookup_table()
        except Exception:
            return False

        selected_faces = [f for f in bm.faces if f.select]
        if not selected_faces:
            return False

        face = selected_faces[0]
        self.target_obj = obj
        self.target_face_index = face.index
        self.target_face_world = self._edit_face_world_vertices(obj, face)
        self.target_normal_world = self._edit_face_normal_world(obj, face)
        self.start_point = self._face_center(self.target_face_world)

        if not self._setup_face_plane(self.target_face_world, self.target_normal_world):
            return False

        self._find_reference_edge_from_point(self.start_point)

        self.preview_offset = self.last_offset_distance or DEFAULT_PREVIEW_OFFSET
        self.cursor_inside = True
        self.outset = False
        self.numeric_negative = False

        self.preview_loop_world = self._offset_polygon_world(
            self.target_face_world,
            self.target_normal_world,
            self.preview_offset,
            outward=self.outset
        )

        self.stage = 1
        context.workspace.status_text_set("偏移：已锁定选中面 | 移动鼠标或输入距离 | Enter确认")
        return True

    # ------------------------------------------------------------------
    # Offset direction / distance
    # ------------------------------------------------------------------

    def _numeric_signed_offset(self, context=None):
        if not (self.num_input.is_active and self.num_input.buffer):
            return None

        # 优先使用全局单位解析，保证面板单位设置能影响偏移工具。
        parsed = self.num_input.parse_length(context) if hasattr(self, 'num_input') else None
        if parsed is not None:
            val = float(parsed)
        else:
            try:
                val = float(self.num_input.buffer) / 1000.0
            except Exception:
                return None

        if self.numeric_negative and val > 0:
            val = -val

        return val

    def _base_outset_from_mouse(self, context, event):
        """
        鼠标在面内：内偏移；
        鼠标在面外：外偏移。
        """
        p_world = self._project_mouse_to_target_plane(context, event)
        if p_world is None:
            return self.outset

        p2 = self._world_to_face_2d(p_world)
        self.cursor_inside = self._point_in_polygon_2d(p2, self.poly2)

        return not self.cursor_inside

    def _mouse_offset_distance(self, context, event):
        """
        跟手算法：
        - 鼠标投影到目标面平面；
        - 计算投影点到“开始点击时锁定的参考边”的垂直距离；
        - 该距离作为 offset 值。
        """
        if self.reference_edge_a2 is None or self.reference_edge_b2 is None:
            return DEFAULT_PREVIEW_OFFSET

        p_world = self._project_mouse_to_target_plane(context, event)
        if p_world is None:
            return self.preview_offset if self.preview_offset > MIN_OFFSET else DEFAULT_PREVIEW_OFFSET

        p2 = self._world_to_face_2d(p_world)
        signed = self._line_signed_distance_2d(
            p2,
            self.reference_edge_a2,
            self.reference_edge_b2
        )

        d = abs(signed)
        return max(d, MIN_OFFSET)

    def _update_offset_state_from_event(self, context, event):
        base_outset = self._base_outset_from_mouse(context, event)

        signed_numeric = self._numeric_signed_offset(context)

        if signed_numeric is not None:
            distance = abs(signed_numeric)
            # 负数反向
            final_outset = (not base_outset) if signed_numeric < 0 else base_outset
        else:
            distance = self._mouse_offset_distance(context, event)
            final_outset = base_outset

        self.preview_offset = max(distance, MIN_OFFSET)
        self.outset = final_outset

        self.preview_loop_world = self._offset_polygon_world(
            self.target_face_world,
            self.target_normal_world,
            self.preview_offset,
            outward=self.outset
        )

    def _apply_last_offset_direction_from_event(self, context, event):
        """
        双击重复时使用上一次距离，但方向仍由当前鼠标面内/面外决定。
        """
        if not self.target_face_world:
            return

        if not self._setup_face_plane(self.target_face_world, self.target_normal_world):
            return

        base_outset = self._base_outset_from_mouse(context, event)
        self.preview_offset = self.last_offset_distance or DEFAULT_PREVIEW_OFFSET
        self.outset = base_outset

        self.preview_loop_world = self._offset_polygon_world(
            self.target_face_world,
            self.target_normal_world,
            self.preview_offset,
            outward=self.outset
        )

    def _get_final_offset(self, context=None):
        signed_numeric = self._numeric_signed_offset(context)
        if signed_numeric is not None:
            return abs(signed_numeric)
        return abs(self.preview_offset)

    # ------------------------------------------------------------------
    # Begin / execute
    # ------------------------------------------------------------------

    def _prepare_target_from_hit(self, context, event):
        self._update_hover(context, event)

        if not self.hit_obj or self.hit_face_index < 0:
            return False

        self.target_obj = self.hit_obj
        self.target_face_index = self.hit_face_index
        self.target_face_world = self.hit_face_world[:]
        self.target_normal_world = self._safe_normal(self.hit_normal_world)
        self.start_point = self.hit_location or self._face_center(self.target_face_world)

        if not self._setup_face_plane(self.target_face_world, self.target_normal_world):
            return False

        self._find_reference_edge_from_point(self.start_point)
        return True

    def _begin_offset(self, context, event):
        if not self._prepare_target_from_hit(context, event):
            return False

        self.preview_offset = DEFAULT_PREVIEW_OFFSET
        self.cursor_inside = True
        self.outset = False
        self.numeric_negative = False

        self._update_offset_state_from_event(context, event)
        self._record_begin_click(event)

        self.stage = 1
        context.workspace.status_text_set("偏移：面内=内偏移，面外=外偏移，双击重复上次距离")
        return True

    def _repeat_last_offset_on_current_target(self, context, event):
        """
        stage == 1 第二次快速点击同一面：
        使用上一次偏移距离重复偏移。
        """
        if not self.target_obj or self.target_face_index < 0:
            return False

        self.preview_offset = self.last_offset_distance or DEFAULT_PREVIEW_OFFSET
        self.numeric_negative = False
        self.num_input.buffer = ""
        self.num_input.is_active = False

        self._apply_last_offset_direction_from_event(context, event)

        ok = self.execute_offset(context)
        self.reset_tool(context, keep_last=True)
        self._try_prime_selected_edit_face(context)
        return ok

    def _repeat_last_offset_on_hit(self, context, event):
        """
        stage == 0 直接双击面：
        使用上一次距离执行一次偏移。
        """
        if not self._prepare_target_from_hit(context, event):
            return False

        self.preview_offset = self.last_offset_distance or DEFAULT_PREVIEW_OFFSET
        self.numeric_negative = False
        self.num_input.buffer = ""
        self.num_input.is_active = False

        self._apply_last_offset_direction_from_event(context, event)

        ok = self.execute_offset(context)
        self.reset_tool(context, keep_last=True)
        self._try_prime_selected_edit_face(context)
        return ok

    # ------------------------------------------------------------------
    # Custom topology
    # ------------------------------------------------------------------

    def _new_face_safe(self, bm, verts):
        verts = [v for v in verts if v is not None]
        if len(verts) < 3:
            return None

        try:
            return bm.faces.new(verts)
        except ValueError:
            try:
                return bm.faces.new(list(reversed(verts)))
            except Exception:
                return None
        except Exception:
            return None

    def _custom_offset_bmesh(self, obj, bm, face_index, distance, outward):
        """
        自建 Offset 拓扑。

        inward:
            删除原面；
            新建内圈点；
            新建内面；
            新建原边界到内圈之间的环形面。

        outward:
            保留原面；
            新建外圈点；
            新建原边界到外圈之间的环形面。
        """
        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        bm.faces.ensure_lookup_table()

        if face_index < 0 or face_index >= len(bm.faces):
            return False

        face = bm.faces[face_index]
        old_verts = list(face.verts)

        if len(old_verts) < 3:
            return False

        mw = obj.matrix_world
        inv = obj.matrix_world.inverted()

        old_world = [mw @ v.co for v in old_verts]
        normal_world = self._safe_normal(obj.matrix_world.to_3x3() @ face.normal)

        offset_world = self._offset_polygon_world(
            old_world,
            normal_world,
            distance,
            outward=outward
        )

        if len(offset_world) != len(old_verts):
            return False

        offset_local = [inv @ p for p in offset_world]
        new_verts = [bm.verts.new(co) for co in offset_local]
        bm.verts.ensure_lookup_table()

        if outward:
            # 保留原面，创建外环面。
            n = len(old_verts)

            for i in range(n):
                old_a = old_verts[i]
                old_b = old_verts[(i + 1) % n]
                new_a = new_verts[i]
                new_b = new_verts[(i + 1) % n]

                self._new_face_safe(bm, [old_b, old_a, new_a, new_b])

        else:
            # 内偏移：删除原面，创建内面 + 环形面。
            n = len(old_verts)

            try:
                bmesh.ops.delete(bm, geom=[face], context='FACES_ONLY')
            except Exception:
                return False

            bm.verts.ensure_lookup_table()
            bm.edges.ensure_lookup_table()
            bm.faces.ensure_lookup_table()

            self._new_face_safe(bm, new_verts)

            for i in range(n):
                old_a = old_verts[i]
                old_b = old_verts[(i + 1) % n]
                new_a = new_verts[i]
                new_b = new_verts[(i + 1) % n]

                self._new_face_safe(bm, [old_a, old_b, new_b, new_a])

        bm.normal_update()

        try:
            bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
        except Exception:
            pass

        return True

    def _execute_offset_object_mode(self, context, obj, face_index, distance, outward):
        if not obj or obj.type != "MESH":
            return False

        if context.active_object and context.active_object.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")

        bpy.ops.object.select_all(action='DESELECT')
        obj.select_set(True)
        context.view_layer.objects.active = obj

        bm = bmesh.new()
        bm.from_mesh(obj.data)

        try:
            ok = self._custom_offset_bmesh(obj, bm, face_index, distance, outward)

            if not ok:
                return False

            bm.to_mesh(obj.data)
            obj.data.update()

            try:
                bpy.ops.ed.undo_push(message="SU Offset")
            except Exception:
                pass

            print(f"[SU Offset] object mode offset distance={distance:.6f} outward={outward}")
            return True

        except Exception as e:
            print(f"[SU Offset] object offset failed: {e}")
            return False

        finally:
            bm.free()

    def _execute_offset_edit_mode(self, context, obj, face_index, distance, outward):
        if not obj or obj.type != "MESH" or obj.mode != "EDIT":
            return False

        bm = bmesh.from_edit_mesh(obj.data)

        try:
            ok = self._custom_offset_bmesh(obj, bm, face_index, distance, outward)

            if not ok:
                return False

            bmesh.update_edit_mesh(obj.data, loop_triangles=False, destructive=True)

            try:
                bpy.ops.ed.undo_push(message="SU Offset Edit")
            except Exception:
                pass

            print(f"[SU Offset] edit mode offset distance={distance:.6f} outward={outward}")
            return True

        except Exception as e:
            print(f"[SU Offset] edit offset failed: {e}")
            return False

    def execute_offset(self, context):
        if not self.target_obj or self.target_face_index < 0:
            return False

        distance = self._get_final_offset(context)
        if distance < MIN_OFFSET:
            return False

        outward = bool(self.outset)

        if self._is_edit_mode(context):
            ok = self._execute_offset_edit_mode(
                context,
                self.target_obj,
                self.target_face_index,
                distance,
                outward
            )
        else:
            ok = self._execute_offset_object_mode(
                context,
                self.target_obj,
                self.target_face_index,
                distance,
                outward
            )

        if ok:
            self._save_last_offset(context, distance)

        return ok

    # ------------------------------------------------------------------
    # Numeric negative support
    # ------------------------------------------------------------------

    def _handle_negative_key(self, event):
        if event.value != "PRESS":
            return False

        if event.type not in {"MINUS", "NUMPAD_MINUS"}:
            return False

        self.numeric_negative = not self.numeric_negative
        self.num_input.is_active = True
        return True

    # ------------------------------------------------------------------
    # Modal
    # ------------------------------------------------------------------

    def on_modal(self, context, event):
        # Blender 默认把 NUMPAD_0 绑定到相机视图。偏移工具进入 Modal 后，
        # 所有数字输入都必须由工具显式吃掉，避免用户输入 0 时触发原生相机切换。
        numeric_events = {
            "ZERO", "ONE", "TWO", "THREE", "FOUR", "FIVE", "SIX", "SEVEN", "EIGHT", "NINE",
            "NUMPAD_0", "NUMPAD_1", "NUMPAD_2", "NUMPAD_3", "NUMPAD_4",
            "NUMPAD_5", "NUMPAD_6", "NUMPAD_7", "NUMPAD_8", "NUMPAD_9",
            "PERIOD", "NUMPAD_PERIOD", "COMMA", "BACK_SPACE",
            "MINUS", "NUMPAD_MINUS",
        }

        if self.stage == 0:
            if event.type == "MOUSEMOVE":
                self._update_hover(context, event)
                context.area.tag_redraw()

            # stage 0 也要吃掉数字键。否则 NUMPAD_0 会穿透到 Blender 原生相机视图。
            # 如果已有编辑模式选中面被预锁定，也允许先输入距离再回车确认。
            if event.value == "PRESS" and event.type in numeric_events:
                if self._handle_negative_key(event) or self.num_input.handle_event(event):
                    if self.target_obj and self.target_face_index >= 0:
                        self._update_offset_state_from_event(context, event)
                    context.area.tag_redraw()
                    return {'RUNNING_MODAL'}
                return {'RUNNING_MODAL'}

            # 如果已经锁定编辑模式选中面，允许 Enter 直接确认默认/上一次偏移
            if event.type in {"RET", "NUMPAD_ENTER"} and event.value == "PRESS":
                if self.target_obj and self.target_face_index >= 0:
                    ok = self.execute_offset(context)
                    self.reset_tool(context, keep_last=True)
                    self._try_prime_selected_edit_face(context)
                    context.area.tag_redraw()
                    return {'RUNNING_MODAL'}

        elif self.stage == 1:
            if event.type in {"RET", "NUMPAD_ENTER"} and event.value == "PRESS":
                self.execute_offset(context)
                self.reset_tool(context, keep_last=True)
                self._try_prime_selected_edit_face(context)
                context.area.tag_redraw()
                return {'RUNNING_MODAL'}

            if self._handle_negative_key(event):
                self._update_offset_state_from_event(context, event)
                context.area.tag_redraw()
                return {'RUNNING_MODAL'}

            if self.num_input.handle_event(event):
                self._update_offset_state_from_event(context, event)
                context.area.tag_redraw()
                return {'RUNNING_MODAL'}

            if event.type == "MOUSEMOVE":
                self._update_offset_state_from_event(context, event)
                context.area.tag_redraw()

        return {'RUNNING_MODAL'}

    def on_confirm(self, context, event):
        if self.stage == 0:
            self._update_hover(context, event)

            if self.hit_obj and self.hit_face_index >= 0:
                is_double = self._is_manual_double_click(event, self.hit_obj, self.hit_face_index)

                if is_double:
                    self._repeat_last_offset_on_hit(context, event)
                    context.area.tag_redraw()
                    return False

            self._begin_offset(context, event)
            context.area.tag_redraw()
            return False

        if self.stage == 1:
            # 修复点：第二下点击如果是快速同面点击，按双击重复上一次距离处理。
            if self._is_stage1_second_click_repeat(event):
                self._repeat_last_offset_on_current_target(context, event)
                context.area.tag_redraw()
                return False

            self.execute_offset(context)

            # 连续偏移：不退出 Modal，只回到悬停状态
            self.reset_tool(context, keep_last=True)
            self._try_prime_selected_edit_face(context)

            context.area.tag_redraw()
            return False

        return False

    # ------------------------------------------------------------------
    # Draw
    # ------------------------------------------------------------------

    def _reference_edge_world(self):
        if (
            self.reference_edge_a2 is None
            or self.reference_edge_b2 is None
            or self.plane_origin is None
        ):
            return []

        return [
            self._face_2d_to_world(self.reference_edge_a2),
            self._face_2d_to_world(self.reference_edge_b2),
        ]

    def draw_overlay_3d(self, context):
        if not hasattr(self, "renderer"):
            return

        if self.stage == 0:
            if self.hit_face_world:
                self.renderer.draw_2d_lines(
                    self.hit_face_world + [self.hit_face_world[0]],
                    color=(1.0, 0.85, 0.1, 1.0),
                    line_width=3.0
                )

            # 编辑模式预锁定面提示
            if self.target_face_world:
                self.renderer.draw_2d_lines(
                    self.target_face_world + [self.target_face_world[0]],
                    color=(0.15, 1.0, 1.0, 0.85),
                    line_width=3.0
                )

        elif self.stage == 1:
            if self.target_face_world:
                self.renderer.draw_2d_lines(
                    self.target_face_world + [self.target_face_world[0]],
                    color=(1.0, 0.85, 0.1, 0.55),
                    line_width=2.0
                )

            ref_edge = self._reference_edge_world()
            if ref_edge:
                self.renderer.draw_2d_lines(
                    ref_edge,
                    color=(1.0, 0.45, 0.0, 1.0),
                    line_width=4.0
                )

            if self.preview_loop_world:
                color = (0.15, 1.0, 1.0, 1.0) if not self.outset else (1.0, 0.25, 1.0, 1.0)
                self.renderer.draw_2d_lines(
                    self.preview_loop_world + [self.preview_loop_world[0]],
                    color=color,
                    line_width=4.0
                )

    def draw_overlay_2d(self, context):
        if not hasattr(self, "renderer"):
            return

        if self.stage == 0:
            text = "偏移工具 | 面内=内偏移 | 面外=外偏移 | 双击重复"
            if self.hover_label:
                text += f" | 悬停: {self.hover_label}"

            if self.target_obj and self.target_face_index >= 0 and self._is_edit_mode(context):
                text += " | 已锁定选中面，Enter确认"

            if self.last_offset_distance:
                text += f" | 上次: {(format_length_value(self.last_offset_distance, context, precision=0) if format_length_value else str(round(self.last_offset_distance * 1000)) + 'mm')}"

        else:
            dist_m = self._get_final_offset()
            dist_label = format_length_value(dist_m, context, precision=0) if format_length_value else f"{dist_m * 1000.0:.0f}mm"
            hints = []
            hints.append("外偏移" if self.outset else "内偏移")
            if self.numeric_negative:
                hints.append("负数反向")
            if self.num_input.is_active and self.num_input.buffer:
                sign = "-" if self.numeric_negative else ""
                hints.append(f"输入: {sign}{self.num_input.buffer}")
            hints.append("双击=重复上次距离")
            draw_measurement_hud(self.renderer, "偏移距离", dist_label, *hints, value_color=HUD_DISTANCE_COLOR)
            return

        self.renderer.draw_text(
            text,
            x=40,
            y=40,
            font_size=22,
            color=(1.0, 1.0, 0.0, 1.0)
        )


def register():
    bpy.utils.register_class(SUOffsetTool)


def unregister():
    bpy.utils.unregister_class(SUOffsetTool)
