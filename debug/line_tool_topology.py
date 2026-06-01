# su_modeling_mode/tools/line_tool.py

import math
import bpy
import bmesh
from mathutils import Vector
from mathutils.geometry import intersect_line_plane
from bpy_extras.view3d_utils import (
    location_3d_to_region_2d,
    region_2d_to_origin_3d,
    region_2d_to_vector_3d,
)

from .base_tool import SUBaseTool
from ..core.overlay_renderer import GhostRenderer
from ..core.numeric_input import NumericInput
from ..core.mesh_ops import create_face_from_vertices, create_edge_chain

try:
    from ..core.inference_snap import InferenceSnapper
except Exception:
    InferenceSnapper = None

try:
    from ..core.topology_split import try_commit_line_to_existing_mesh
except Exception:
    try_commit_line_to_existing_mesh = None


AXIS_X = Vector((1.0, 0.0, 0.0))
AXIS_Y = Vector((0.0, 1.0, 0.0))
AXIS_Z = Vector((0.0, 0.0, 1.0))

AXIS_DEFS = [
    ("X", "红轴", AXIS_X, (1.0, 0.05, 0.05, 1.0), 1.00),
    ("Y", "绿轴", AXIS_Y, (0.05, 0.95, 0.10, 1.0), 1.00),
    # Z 轴给予更高权重，解决“蓝轴不灵敏”的手感问题。
    ("Z", "蓝轴", AXIS_Z, (0.15, 0.35, 1.0, 1.0), 1.45),
]

DEFAULT_LINE_COLOR = (1.0, 1.0, 1.0, 1.0)
PREVIEW_COLOR = (1.0, 0.85, 0.1, 1.0)
CLOSE_COLOR = (1.0, 0.25, 0.05, 1.0)
POINT_COLOR = (1.0, 1.0, 0.0, 1.0)
TOPOLOGY_COLOR = (0.15, 1.0, 0.45, 1.0)


class SULineTool(SUBaseTool):
    bl_idname = "su_mode.line_tool"
    bl_label = "SU Line Tool"

    def reset_tool(self, context):
        self.points = []
        self.point_snaps = []
        self.free_segments = []
        self.has_topology_commits = False
        self.current_point = None
        self.preview_point = None
        self.last_mouse_point = None
        self.snap_result = None
        self.snap_label = ""
        self.axis_label = ""
        self.axis_color = None
        self.is_axis_locked = False
        self.close_loop_ready = False
        self.hover_point = None
        self.topology_label = ""
        if hasattr(self, "num_input"):
            self.num_input.buffer = ""
            self.num_input.is_active = False
        self._safe_status(context, "画线：点击设置起点 | 靠近端点/中点/边/面自动吸附")

    def on_invoke(self, context, event):
        self.renderer = GhostRenderer()
        self.num_input = NumericInput()
        self.snapper = InferenceSnapper() if InferenceSnapper else None
        self.points = []
        self.point_snaps = []
        self.free_segments = []
        self.has_topology_commits = False
        self.current_point = None
        self.preview_point = None
        self.last_mouse_point = None
        self.snap_result = None
        self.snap_label = ""
        self.axis_label = ""
        self.axis_color = None
        self.is_axis_locked = False
        self.close_loop_ready = False
        self.hover_point = None
        self.topology_label = ""
        self._safe_status(context, "画线：点击设置起点 | 支持端点/中点/垂足/圆心/轴向推理/面分割")
        return True

    def on_modal(self, context, event):
        if event.type == 'MOUSEMOVE':
            self._update_preview(context, event)
            context.area.tag_redraw()
            return {'RUNNING_MODAL'}

        # Enter: numeric input active => 提交当前数值线段；否则结束开放线链。
        if event.type in {'RET', 'NUMPAD_ENTER'} and event.value == 'PRESS':
            if self.points and self.num_input.is_active and self.num_input.buffer:
                self._update_preview(context, event, use_numeric=True)
                self._commit_current_segment(context)
                context.area.tag_redraw()
                return {'RUNNING_MODAL'}

            if self.points:
                self._finish_open_chain(context)
                context.area.tag_redraw()
                return {'RUNNING_MODAL'}

        if self.num_input.handle_event(event):
            self._update_preview(context, event, use_numeric=True)
            context.area.tag_redraw()
            return {'RUNNING_MODAL'}

        return {'RUNNING_MODAL'}

    def on_confirm(self, context, event):
        # SUBaseTool 一般会在左键时调用此方法。返回 False 表示工具继续常驻。
        if self.current_point is None:
            self._update_preview(context, event)

        if self.current_point is None:
            return False

        if not self.points:
            self.points.append(Vector(self.current_point))
            self.point_snaps.append(self.snap_result)
            self.num_input.buffer = ""
            self.num_input.is_active = False
            self._safe_status(context, "画线：指定下一点 | 可盲打长度(mm)，Enter确认")
            return False

        self._commit_current_segment(context)
        return False

    # ------------------------------------------------------------------
    # Preview / inference
    # ------------------------------------------------------------------

    def _update_preview(self, context, event, use_numeric=False):
        mouse_pos = (event.mouse_region_x, event.mouse_region_y)
        source = self.points[-1] if self.points else None

        self.snap_result = None
        self.snap_label = ""
        self.axis_label = ""
        self.axis_color = None
        self.is_axis_locked = False
        self.close_loop_ready = False
        self.topology_label = ""

        # 1) 几何关键点吸附：端点/中点/垂足/圆心/边/面。
        snap = None
        if self.snapper:
            snap = self.snapper.find(context, mouse_pos, source_point=source)

        if snap:
            point = Vector(snap.point)
            self.snap_result = snap
            self.snap_label = snap.label
        else:
            point = self._fallback_mouse_point(context, mouse_pos, source)

        if point is None:
            return

        # 2) 从第二点开始，应用轴向推理。端点/中点/圆心/垂足优先；普通边/面点可被轴向覆盖。
        if source is not None:
            high_priority_snap = snap and snap.kind in {"ENDPOINT", "MIDPOINT", "CENTER", "PERPENDICULAR"}
            if not high_priority_snap:
                axis = self._axis_inference_point(context, mouse_pos, source, point)
                if axis:
                    point, self.axis_label, self.axis_color = axis
                    self.is_axis_locked = True
                    self.snap_label = self.axis_label

            # 3) 首尾闭合嗅探：接近起点时自动闭合。
            if len(self.points) >= 3:
                first = self.points[0]
                first_2d = location_3d_to_region_2d(context.region, context.region_data, first)
                if first_2d is not None:
                    dpx = math.hypot(first_2d.x - mouse_pos[0], first_2d.y - mouse_pos[1])
                    if dpx <= 16.0 or (point - first).length <= 0.15:
                        point = Vector(first)
                        self.close_loop_ready = True
                        self.snap_label = "闭合"
                        self.axis_color = CLOSE_COLOR

            # 4) 盲打长度：沿当前推理方向或鼠标方向给出精确长度，单位 mm。
            if use_numeric or (self.num_input.is_active and self.num_input.buffer):
                numeric_point = self._numeric_point(source, point)
                if numeric_point is not None:
                    point = numeric_point
                    # 数值输入产生的点不一定仍等于原吸附点，避免拓扑误切。
                    self.snap_result = None
                    if self.snap_label not in {"红轴", "绿轴", "蓝轴"}:
                        self.snap_label = ""

        self.current_point = Vector(point)
        self.preview_point = Vector(point)
        self.last_mouse_point = Vector(point)

    def _fallback_mouse_point(self, context, mouse_pos, source=None):
        """No snap candidate: use scene ray cast, then drawing plane fallback."""
        region = context.region
        rv3d = context.region_data
        depsgraph = context.evaluated_depsgraph_get()
        ro = region_2d_to_origin_3d(region, rv3d, mouse_pos)
        rd = region_2d_to_vector_3d(region, rv3d, mouse_pos).normalized()

        hit, loc, normal, index, obj, matrix = context.scene.ray_cast(depsgraph, ro, rd)
        if hit:
            return Vector(loc)

        # If drawing has started, use a plane through the last point.
        if source is not None:
            view_normal = rv3d.view_rotation @ Vector((0.0, 0.0, -1.0))
            p = intersect_line_plane(ro, ro + rd * 100000.0, source, view_normal, False)
            if p is not None:
                return Vector(p)
            p = intersect_line_plane(ro, ro + rd * 100000.0, source, AXIS_Z, False)
            if p is not None:
                return Vector(p)

        # First point fallback: world XY plane.
        p = intersect_line_plane(ro, ro + rd * 100000.0, Vector((0.0, 0.0, 0.0)), AXIS_Z, False)
        return Vector(p) if p is not None else None

    def _axis_inference_point(self, context, mouse_pos, source, candidate):
        """Return axis-locked point using both 3D angle and screen-space direction.

        This is the key fix for Z/blue-axis sensitivity. The point is not derived from
        a flat work plane; it is computed as the closest point between mouse ray and
        the infinite axis line through the start point. That allows vertical movement
        even when the normal work plane would keep Z unchanged.
        """
        region = context.region
        rv3d = context.region_data
        source = Vector(source)
        candidate = Vector(candidate)
        mouse_vec = Vector((float(mouse_pos[0]), float(mouse_pos[1])))

        source_2d = location_3d_to_region_2d(region, rv3d, source)
        if source_2d is None:
            return None
        source_2d_v = Vector((source_2d.x, source_2d.y))
        mouse_delta = mouse_vec - source_2d_v
        mouse_len = mouse_delta.length

        ro = region_2d_to_origin_3d(region, rv3d, mouse_pos)
        rd = region_2d_to_vector_3d(region, rv3d, mouse_pos).normalized()

        raw_vec = candidate - source
        raw_len = raw_vec.length

        best = None
        for axis_key, axis_label, axis_vec, color, bonus in AXIS_DEFS:
            axis_vec = axis_vec.normalized()

            # 3D direction score.
            angle_3d = 999.0
            if raw_len > 1e-6:
                dot = max(-1.0, min(1.0, abs(raw_vec.normalized().dot(axis_vec))))
                angle_3d = math.degrees(math.acos(dot))

            # Screen direction score.
            axis_screen_score = 999.0
            axis_end_2d = location_3d_to_region_2d(region, rv3d, source + axis_vec * max(raw_len, 1.0))
            axis_neg_2d = location_3d_to_region_2d(region, rv3d, source - axis_vec * max(raw_len, 1.0))
            if mouse_len > 2.0 and axis_end_2d is not None and axis_neg_2d is not None:
                dir_a = Vector((axis_end_2d.x, axis_end_2d.y)) - source_2d_v
                dir_b = Vector((axis_neg_2d.x, axis_neg_2d.y)) - source_2d_v
                if dir_a.length > 1e-6:
                    da = angle_between_2d(mouse_delta, dir_a)
                    axis_screen_score = min(axis_screen_score, da)
                if dir_b.length > 1e-6:
                    db = angle_between_2d(mouse_delta, dir_b)
                    axis_screen_score = min(axis_screen_score, db)

            # Compute actual 3D point on axis from ray-axis closest approach.
            axis_point, signed_len = closest_point_ray_to_axis(ro, rd, source, axis_vec)
            if axis_point is None:
                # Last resort: project raw candidate onto axis.
                signed_len = raw_vec.dot(axis_vec)
                axis_point = source + axis_vec * signed_len

            # Thresholds: Z uses bonus to become easier to acquire.
            accept_3d = angle_3d <= (16.0 * bonus)
            accept_screen = axis_screen_score <= (14.0 * bonus)
            if not (accept_3d or accept_screen):
                continue

            # Lower score wins. Z bonus lowers the score, making blue-axis acquisition stronger.
            score = min(angle_3d, axis_screen_score) / bonus
            # Avoid tiny jitter snapping.
            if abs(signed_len) < 0.0005:
                continue
            if best is None or score < best[0]:
                best = (score, axis_point, axis_label, color)

        if best:
            return Vector(best[1]), best[2], best[3]
        return None

    def _numeric_point(self, source, current):
        if not self.num_input.is_active or not self.num_input.buffer:
            return None
        try:
            # SU-style: user enters millimeters; Blender scene uses meters in this plugin.
            length = float(self.num_input.buffer) / 1000.0
        except Exception:
            return None

        direction = Vector(current) - Vector(source)
        if direction.length <= 1e-8:
            # If no direction yet, default to X axis.
            direction = AXIS_X
        else:
            direction.normalize()
        return Vector(source) + direction * length

    # ------------------------------------------------------------------
    # Commit geometry
    # ------------------------------------------------------------------

    def _commit_current_segment(self, context):
        if not self.points or self.current_point is None:
            return

        p = Vector(self.current_point)
        last = Vector(self.points[-1])
        if (p - last).length <= 1e-6:
            return

        if self.close_loop_ready and len(self.points) >= 3:
            # 第三阶段会把“已有面上闭合轮廓切面”加入 topology_split。
            # 当前保守策略：如果没有混入已有拓扑提交，仍用旧逻辑生成独立面。
            closed = list(self.points)
            closed.append(self.points[0])
            if not self.has_topology_commits:
                create_face_from_vertices(context, closed)
            else:
                self._commit_free_segments(context)
            self.reset_tool(context)
            return

        start_snap = self.point_snaps[-1] if self.point_snaps else None
        end_snap = self.snap_result

        topology_done = False
        topology_label = ""
        if try_commit_line_to_existing_mesh is not None:
            topology_done, topology_label = try_commit_line_to_existing_mesh(
                context=context,
                start_world=last,
                end_world=p,
                start_snap=start_snap,
                end_snap=end_snap,
            )

        if topology_done:
            self.has_topology_commits = True
            self.topology_label = topology_label or "已写入模型"
            self.axis_color = TOPOLOGY_COLOR
        else:
            # Keep the old behavior for free-space lines. These are only written
            # when the user presses Enter or closes a loop.
            self.free_segments.append((Vector(last), Vector(p)))
            self.topology_label = ""

        self.points.append(p)
        self.point_snaps.append(end_snap)
        self.num_input.buffer = ""
        self.num_input.is_active = False
        self.current_point = p
        self.preview_point = None
        self.snap_label = topology_label or ""
        self.axis_label = ""
        self._safe_status(context, "画线：继续指定下一点 | Enter结束开放线链")

    def _finish_open_chain(self, context):
        if len(self.points) < 2:
            self.reset_tool(context)
            return

        if self.free_segments:
            # If every segment is free and no existing topology was edited, preserve
            # the previous clean single-chain behavior.
            if not self.has_topology_commits and len(self.free_segments) == len(self.points) - 1:
                create_edge_chain(context, self.points)
            else:
                self._commit_free_segments(context)

        self.reset_tool(context)

    def _commit_free_segments(self, context):
        """Write non-topology segments as one loose-edge mesh.

        This prevents duplicates when a chain mixes existing-face splits and free
        space line segments.
        """
        if not self.free_segments:
            return False

        mesh_name = "SU_Edges"
        mesh_data = bpy.data.meshes.new(mesh_name)
        obj = bpy.data.objects.new(mesh_name, mesh_data)
        context.collection.objects.link(obj)

        bm = bmesh.new()
        vert_map = {}

        def get_vert(world_point):
            key = tuple(round(float(c), 6) for c in world_point)
            v = vert_map.get(key)
            if v is None:
                v = bm.verts.new(Vector(world_point))
                vert_map[key] = v
            return v

        try:
            for a, b in self.free_segments:
                va = get_vert(a)
                vb = get_vert(b)
                if va != vb:
                    try:
                        bm.edges.new((va, vb))
                    except ValueError:
                        pass
            bm.to_mesh(mesh_data)
        finally:
            bm.free()

        if context.active_object and context.active_object.mode != 'OBJECT':
            try:
                bpy.ops.object.mode_set(mode='OBJECT')
            except Exception:
                pass
        try:
            bpy.ops.object.select_all(action='DESELECT')
        except Exception:
            pass
        obj.select_set(True)
        context.view_layer.objects.active = obj
        return True

    # ------------------------------------------------------------------
    # Drawing
    # ------------------------------------------------------------------

    def draw_overlay_3d(self, context):
        if not hasattr(self, "renderer"):
            return

        # Draw committed polyline.
        if len(self.points) >= 2:
            self.renderer.draw_2d_lines(self.points, color=DEFAULT_LINE_COLOR, line_width=2.0)

        # Draw preview segment.
        if self.points and self.current_point is not None:
            color = self.axis_color or PREVIEW_COLOR
            if self.close_loop_ready:
                color = CLOSE_COLOR
            self.renderer.draw_2d_lines([self.points[-1], self.current_point], color=color, line_width=3.0)

        # Draw small snap marker cross in 3D overlay.
        if self.current_point is not None and (self.snap_label or self.close_loop_ready):
            self._draw_marker(context, self.current_point, self.axis_color or POINT_COLOR)

    def draw_overlay_2d(self, context):
        if not hasattr(self, "renderer"):
            return

        lines = []
        if self.points and self.current_point is not None:
            dist_mm = (self.current_point - self.points[-1]).length * 1000.0
            if self.num_input.is_active and self.num_input.buffer:
                lines.append(f"长度: {self.num_input.buffer}")
            else:
                lines.append(f"长度: {dist_mm:.0f}")

        if self.topology_label:
            lines.append(f"拓扑: {self.topology_label}")
        if self.snap_label:
            lines.append(f"推理: {self.snap_label}")
        elif self.axis_label:
            lines.append(f"推理: {self.axis_label}")

        if lines:
            self.renderer.draw_text("  |  ".join(lines), x=40, y=40, font_size=22, color=(1.0, 1.0, 0.0, 1.0))

    def _draw_marker(self, context, point, color):
        """Draw a small cross marker centered at a 3D point."""
        region = context.region
        rv3d = context.region_data
        p2 = location_3d_to_region_2d(region, rv3d, point)
        if p2 is None:
            return

        # Convert a few pixels to a rough world scale near the point.
        # The renderer only has 3D line drawing, so make a tiny 3D cross.
        view_right = rv3d.view_rotation @ Vector((1.0, 0.0, 0.0))
        view_up = rv3d.view_rotation @ Vector((0.0, 1.0, 0.0))
        scale = max(0.015, abs((rv3d.view_location - point).length) * 0.008)
        a = point - view_right * scale
        b = point + view_right * scale
        c = point - view_up * scale
        d = point + view_up * scale
        self.renderer.draw_2d_lines([a, b], color=color, line_width=2.5)
        self.renderer.draw_2d_lines([c, d], color=color, line_width=2.5)

    def _safe_status(self, context, text):
        try:
            context.workspace.status_text_set(text)
        except Exception:
            pass


def angle_between_2d(a, b):
    if a.length <= 1e-8 or b.length <= 1e-8:
        return 999.0
    dot = max(-1.0, min(1.0, a.normalized().dot(b.normalized())))
    return math.degrees(math.acos(abs(dot)))


def closest_point_ray_to_axis(ray_origin, ray_dir, axis_origin, axis_dir):
    """Closest point on infinite axis line to the mouse ray.

    Returns (point_on_axis, signed_axis_distance_from_axis_origin).
    """
    ray_origin = Vector(ray_origin)
    ray_dir = Vector(ray_dir).normalized()
    axis_origin = Vector(axis_origin)
    axis_dir = Vector(axis_dir).normalized()

    # Solve closest points between two lines:
    # L1 = ray_origin + t * ray_dir
    # L2 = axis_origin + s * axis_dir
    w0 = ray_origin - axis_origin
    a = ray_dir.dot(ray_dir)
    b = ray_dir.dot(axis_dir)
    c = axis_dir.dot(axis_dir)
    d = ray_dir.dot(w0)
    e = axis_dir.dot(w0)
    denom = a * c - b * b
    if abs(denom) <= 1e-10:
        return None, 0.0

    s = (a * e - b * d) / denom
    point = axis_origin + axis_dir * s
    return point, s


def register():
    bpy.utils.register_class(SULineTool)


def unregister():
    bpy.utils.unregister_class(SULineTool)
