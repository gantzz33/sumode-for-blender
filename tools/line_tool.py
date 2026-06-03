# su_modeling_mode/tools/line_tool.py
# SU Line Tool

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
from ..core.hud import draw_snap_mouse_label, draw_measurement_hud, HUD_DISTANCE_COLOR
try:
    from ..preferences import format_length_value
except Exception:
    format_length_value = None
from ..core.mesh_ops import create_face_from_vertices, create_edge_chain
from ..core.profile_loop import find_closed_profile_points
from ..core.fsm import (
    SUStateMachine,
    STATE_IDLE,
    STATE_FIRST_POINT_SET,
    STATE_PREVIEW,
    STATE_TYPING,
    STATE_CONFIRMING,
    STATE_CANCELLED,
)
from ..ops.transaction import safe_execute

try:
    from ..core.inference_snap import InferenceSnapper
except Exception:
    InferenceSnapper = None

try:
    from ..core.topology_split import (
        try_commit_line_to_existing_mesh,
        try_commit_loop_to_existing_mesh,
        try_commit_closed_loop_to_existing_mesh,
        try_split_rectangle_in_existing_face,
    )
except Exception:
    try_commit_line_to_existing_mesh = None
    try_commit_loop_to_existing_mesh = None
    try_commit_closed_loop_to_existing_mesh = None
    try_split_rectangle_in_existing_face = None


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
CLOSE_WORLD_TOL = 0.150  # 150mm, matches SU-like close-loop sniffing
PROFILE_LOOP_TOL = 0.003
PROFILE_CURVE_SAMPLES = 24


class SULineTool(SUBaseTool):
    bl_idname = "su_mode.line_tool"
    bl_label = "SU Line Tool"

    def reset_tool(self, context):
        self.points = []
        self.point_snaps = []
        self.free_segments = []
        self.free_edge_obj = None
        self.has_topology_commits = False
        self.current_point = None
        self.preview_point = None
        self.last_mouse_point = None
        self.snap_result = None
        self.snap_label = ""
        self.mouse_x = 40
        self.mouse_y = 80
        self.axis_label = ""
        self.axis_color = None
        self.is_axis_locked = False
        self.close_loop_ready = False
        self.hover_point = None
        self.topology_label = ""
        # When the first point is picked on an existing face, lock subsequent
        # preview points to that face plane. This is critical for SU-style
        # drawing on vertical/side faces: global axis inference may otherwise
        # produce points that look close on screen but are microscopically or
        # materially off the target face, causing closed-loop topology cutting
        # to fail and fall back to a separate floating face.
        self.drawing_face_obj = None
        self.drawing_face_index = None
        self.drawing_face_origin = None
        self.drawing_face_normal = None
        if hasattr(self, "num_input"):
            self.num_input.buffer = ""
            self.num_input.is_active = False
        if hasattr(self, "fsm"):
            self.fsm.reset()
        self._safe_status(context, "画线：点击设置起点 | 靠近端点/中点/边/面自动吸附")

    def on_invoke(self, context, event):
        self.renderer = GhostRenderer()
        self.num_input = NumericInput()
        self.fsm = SUStateMachine(initial_state=STATE_IDLE)
        self._su_tx_active = False
        self._explicit_cancel = False
        self.snapper = InferenceSnapper() if InferenceSnapper else None
        self.points = []
        self.point_snaps = []
        self.free_segments = []
        self.free_edge_obj = None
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
        self.drawing_face_obj = None
        self.drawing_face_index = None
        self.drawing_face_origin = None
        self.drawing_face_normal = None
        self._safe_status(context, "画线：点击设置起点 | 支持端点/中点/垂足/圆心/轴向推理/面分割")
        return True

    def on_modal(self, context, event):
        if event.type == 'MOUSEMOVE':
            # Phase 1 FSM rule: while the user is typing a numeric length,
            # do not keep refreshing snap state from mouse movement.
            if hasattr(self, "fsm") and self.fsm.is_state(STATE_TYPING):
                context.area.tag_redraw()
                return {'RUNNING_MODAL'}
            if hasattr(self, "fsm") and self.points:
                self.fsm.transition_to(STATE_PREVIEW)
            self._update_preview(context, event)
            context.area.tag_redraw()
            return {'RUNNING_MODAL'}

        # Enter 行为修正：
        # 1) 如果已经有起点，并且当前预览点有效，则 Enter 先确认当前线段；
        # 2) 如果没有待确认预览线段，再结束开放线链。
        # 这更接近 SU，也修复了“拖出一条线后按回车没有切面”的问题。
        if event.type in {'RET', 'NUMPAD_ENTER'} and event.value == 'PRESS':
            if self.points:
                if self.num_input.is_active and self.num_input.buffer:
                    self._update_preview(context, event, use_numeric=True)
                # V5 hotfix: Enter must confirm the preview segment. If the preview
                # point is close to the first point, force a closed loop before commit.
                self._force_close_if_needed()
                if self.current_point is not None and (Vector(self.current_point) - Vector(self.points[-1])).length > 1e-6:
                    self._commit_current_segment(context)
                else:
                    self._finish_open_chain(context)

                context.area.tag_redraw()
                return {'RUNNING_MODAL'}

        if self.num_input.handle_event(event):
            if hasattr(self, "fsm"):
                self.fsm.transition_to(STATE_TYPING)
            self._update_preview(context, event, use_numeric=True)
            context.area.tag_redraw()
            return {'RUNNING_MODAL'}

        return {'RUNNING_MODAL'}

    def on_confirm(self, context, event):
        # SUBaseTool 会把左键与 Enter 都路由到这里。必须区分来源，
        # 否则 Enter 会绕开 on_modal，开放折线就无法正常结束。
        if event.type in {'RET', 'NUMPAD_ENTER'}:
            return self._handle_enter_confirm(context, event)

        if self.current_point is None:
            self._update_preview(context, event)

        if self.current_point is None:
            return False

        if not self.points:
            self._set_drawing_face_from_snap(context, self.snap_result)
            if self.drawing_face_origin is not None and self.drawing_face_normal is not None:
                self.current_point = self._project_to_drawing_face(Vector(self.current_point))
            self.points.append(Vector(self.current_point))
            self.point_snaps.append(self.snap_result)
            self.num_input.buffer = ""
            self.num_input.is_active = False
            if hasattr(self, "fsm"):
                self.fsm.transition_to(STATE_FIRST_POINT_SET)
            self._safe_status(context, "画线：指定下一点 | 连续画线，闭合自动成面，Enter结束开放线链")
            return False

        self._force_close_if_needed()
        self._commit_current_segment(context)
        return False

    def _handle_enter_confirm(self, context, event):
        if not self.points:
            return False

        if self.num_input.is_active and self.num_input.buffer:
            self._update_preview(context, event, use_numeric=True)

        self._force_close_if_needed()

        # 有有效预览点时，Enter 先确认当前段；没有待确认段时，
        # Enter 才把开放折线写入真实网格。这样数值输入和连续画线都顺滑。
        if self.current_point is not None:
            last = Vector(self.points[-1])
            cur = Vector(self.current_point)
            if (cur - last).length > 1e-6:
                self._commit_current_segment(context)
                return False

        self._finish_open_chain(context)
        return False

    def on_cancel(self, context, event):
        self._explicit_cancel = True
        if hasattr(self, "fsm"):
            self.fsm.transition_to(STATE_CANCELLED)
        self.reset_tool(context)

    def on_cleanup(self, context):
        # 从工具栏或快捷键切到其他工具时，保留已经点选完成的开放折线；
        # ESC/右键取消时 on_cancel 会先清空，不会误写入。
        if getattr(self, "_explicit_cancel", False):
            return
        try:
            if len(getattr(self, "points", [])) >= 2:
                self._finish_open_chain(context)
        except Exception as exc:
            print(f"[SU Line] cleanup finish skipped: {type(exc).__name__}: {exc}")


    def _set_drawing_face_from_snap(self, context, snap):
        """Lock drawing to the face plane indicated by an ON_FACE snap.

        The snapper stores ON_FACE.extra as the polygon index from ray_cast.
        For edge/midpoint/endpoint snaps there may be no unique face, so this
        method only locks when it can identify a polygon safely.
        """
        if snap is None:
            return False
        obj = getattr(snap, "obj", None)
        kind = getattr(snap, "kind", None)
        face_index = getattr(snap, "extra", None)
        if obj is None or getattr(obj, "type", None) != 'MESH':
            return False
        if kind != "ON_FACE":
            return False
        try:
            face_index = int(face_index)
        except Exception:
            return False
        if face_index < 0 or face_index >= len(obj.data.polygons):
            return False
        poly = obj.data.polygons[face_index]
        if not poly.vertices:
            return False
        origin = obj.matrix_world @ obj.data.vertices[poly.vertices[0]].co
        normal = (obj.matrix_world.to_3x3() @ poly.normal).normalized()
        if normal.length <= 1e-8:
            return False
        self.drawing_face_obj = obj
        self.drawing_face_index = face_index
        self.drawing_face_origin = Vector(origin)
        self.drawing_face_normal = Vector(normal)
        return True

    def _project_to_drawing_face(self, point):
        if self.drawing_face_origin is None or self.drawing_face_normal is None:
            return Vector(point)
        p = Vector(point)
        n = Vector(self.drawing_face_normal).normalized()
        return p - n * ((p - self.drawing_face_origin).dot(n))

    def _force_close_if_needed(self):
        """Force preview point to the first point when the user is closing a loop."""
        if len(self.points) < 3 or self.current_point is None:
            return False
        first = Vector(self.points[0])
        cur = Vector(self.current_point)
        if self.close_loop_ready or (cur - first).length <= CLOSE_WORLD_TOL:
            self.current_point = first.copy()
            self.preview_point = first.copy()
            self.close_loop_ready = True
            self.snap_label = "闭合"
            self.axis_color = CLOSE_COLOR
            return True
        return False

    # ------------------------------------------------------------------
    # Preview / inference
    # ------------------------------------------------------------------

    def _update_preview(self, context, event, use_numeric=False):
        self.mouse_x = getattr(event, "mouse_region_x", getattr(self, "mouse_x", 40))
        self.mouse_y = getattr(event, "mouse_region_y", getattr(self, "mouse_y", 80))
        mouse_pos = (self.mouse_x, self.mouse_y)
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

        # If the line started on a face, force the preview point back onto that
        # same face plane after axis/numeric inference. This preserves the feel
        # of red/green/blue inference while keeping the final loop truly coplanar
        # with the face that should be cut.
        if source is not None and self.drawing_face_origin is not None and self.drawing_face_normal is not None:
            point = self._project_to_drawing_face(Vector(point))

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
            length = self.num_input.parse_length(bpy.context)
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
    # Existing-face closed loop commit
    # ------------------------------------------------------------------

    def _try_commit_closed_loop_to_existing_face(self, context, closed_points):
        """Try to cut a closed loop into the locked existing face.

        V10 fix:
        Rectangle tool already uses try_split_rectangle_in_existing_face() and
        produces correct push-through topology. Line tool now routes four-point
        closed loops through the same deterministic path whenever it started on
        a face. This prevents the Line tool from creating a different internal
        topology that later fails during Push/Pull hole creation.
        """
        pts = [Vector(p) for p in closed_points]
        if len(pts) < 3:
            return False, ""

        # First priority: if the line chain started on a face and the loop is a
        # four-corner rectangle/profile, use the exact same topology path as the
        # Rectangle tool.
        if (
            len(pts) == 4
            and self.drawing_face_obj is not None
            and self.drawing_face_index is not None
            and try_split_rectangle_in_existing_face is not None
        ):
            try:
                ok = try_split_rectangle_in_existing_face(
                    context,
                    pts,
                    target_obj=self.drawing_face_obj,
                    target_face_index=self.drawing_face_index,
                )
                if ok:
                    return True, "闭合轮廓已切入面"
            except Exception as exc:
                print(f"[SU Line] rectangle-loop topology skipped: {type(exc).__name__}: {exc}")

        # Second priority: newer topology API, with explicit target face.
        if try_commit_closed_loop_to_existing_mesh is not None:
            try:
                ok = try_commit_closed_loop_to_existing_mesh(
                    context,
                    pts,
                    target_obj=self.drawing_face_obj,
                    target_face_index=self.drawing_face_index,
                )
                if ok:
                    return True, "闭合轮廓已切入面"
            except TypeError:
                try:
                    ok = try_commit_closed_loop_to_existing_mesh(context, pts)
                    if ok:
                        return True, "闭合轮廓已切入面"
                except Exception as exc:
                    print(f"[SU Line] closed-loop topology skipped: {type(exc).__name__}: {exc}")
            except Exception as exc:
                print(f"[SU Line] closed-loop topology skipped: {type(exc).__name__}: {exc}")

        # Third priority: legacy line topology API using snap hints.
        if try_commit_loop_to_existing_mesh is not None:
            try:
                done, label = try_commit_loop_to_existing_mesh(
                    context=context,
                    loop_world=pts,
                    snaps=list(self.point_snaps),
                )
                if done:
                    return True, label or "闭合轮廓已切入面"
            except Exception as exc:
                print(f"[SU Line] legacy loop topology skipped: {type(exc).__name__}: {exc}")

        return False, ""

    # ------------------------------------------------------------------
    # Commit geometry
    # ------------------------------------------------------------------

    def _commit_current_segment(self, context):
        if not getattr(self, "_su_tx_active", False):
            def _run():
                self._su_tx_active = True
                try:
                    if hasattr(self, "fsm"):
                        self.fsm.transition_to(STATE_CONFIRMING)
                    return self._commit_current_segment(context)
                finally:
                    self._su_tx_active = False
            return safe_execute("SU Line Commit Segment", _run)

        if not self.points or self.current_point is None:
            return

        p = Vector(self.current_point)
        if self.drawing_face_origin is not None and self.drawing_face_normal is not None:
            p = self._project_to_drawing_face(p)
            self.current_point = p
            self.preview_point = p
        last = Vector(self.points[-1])
        if (p - last).length <= 1e-6:
            return

        if self.close_loop_ready and len(self.points) >= 3:
            # V5 hotfix: reliable closed-loop face creation.
            # Build the loop from already committed points. The current preview
            # point has been forced to the first point by _force_close_if_needed().
            closed = [Vector(p) for p in self.points]

            # Replace temporary loose edges with the final face/topology.
            self._remove_live_free_edges()

            loop_done, loop_label = self._try_commit_closed_loop_to_existing_face(context, closed)

            if loop_done:
                self.has_topology_commits = True
                self.topology_label = loop_label or "闭合轮廓已切入面"
                self.axis_color = TOPOLOGY_COLOR
            else:
                closed_for_face = list(closed)
                closed_for_face.append(closed_for_face[0])
                ok = create_face_from_vertices(context, closed_for_face)
                print(f"[SU Line] closed face create: {ok}")

            self.reset_tool(context)
            return

        start_snap = self.point_snaps[-1] if self.point_snaps else None
        end_snap = self.snap_result
        topology_label = ""

        # 连续画线核心修复：自由空间线段不再立即写入并 reset。
        # 先把折线链保存在内存与 overlay 里，继续使用最后一点作为下一段起点；
        # 闭合时直接成面，开放链在 Enter 或工具切换时一次性写入。
        topology_done = False
        if self._should_commit_segment_immediately(start_snap, end_snap):
            if try_commit_line_to_existing_mesh is not None:
                try:
                    topology_done, topology_label = try_commit_line_to_existing_mesh(
                        context=context,
                        start_world=last,
                        end_world=p,
                        start_snap=start_snap,
                        end_snap=end_snap,
                    )
                except Exception as exc:
                    print(f"[SU Line] immediate topology skipped: {type(exc).__name__}: {exc}")
                    topology_done, topology_label = False, ""
            if topology_done:
                self.has_topology_commits = True
                self.topology_label = topology_label or "已写入模型"
                self.axis_color = TOPOLOGY_COLOR

        if not topology_done:
            self.free_segments.append((Vector(last), Vector(p), start_snap, end_snap))
            # Keep free-space line segments visible immediately.  The release
            # line tool delayed writing loose edges until Enter/cleanup, which
            # made a simple two-click line look like it was not created.
            # Here we maintain one live SU_Edges object while the polyline is
            # being drawn.  If the chain later closes, the live edge object is
            # removed and replaced by an SU_Face.
            self._update_live_free_edges(context)
            self.topology_label = ""
            profile_done, profile_label = self._try_create_face_from_existing_profile(context, last, p)
            if profile_done:
                self.topology_label = profile_label
                self.axis_color = TOPOLOGY_COLOR
                self.reset_tool(context)
                return

        if self.drawing_face_origin is None:
            self._set_drawing_face_from_snap(context, start_snap or end_snap)
        self.points.append(p)
        self.point_snaps.append(end_snap)
        self.num_input.buffer = ""
        self.num_input.is_active = False
        self.current_point = p
        self.preview_point = None
        self.snap_label = topology_label or ""
        self.axis_label = ""
        self._safe_status(context, "画线：继续指定下一点 | 闭合自动成面 | Enter结束开放线链")

    def _should_commit_segment_immediately(self, start_snap, end_snap):
        """Return True only when the segment is explicitly attached to existing topology.

        V6 split any segment lying on a face immediately. That worked for a
        single across-face cut, but it prevented drawing a closed rectangle
        inside a face because the first side already split the face. V7 delays
        generic ON_FACE/internal segments until Enter/closure.
        """
        boundary_kinds = {"ENDPOINT", "MIDPOINT", "ON_EDGE", "PERPENDICULAR"}
        for snap in (start_snap, end_snap):
            kind = getattr(snap, "kind", None) if snap is not None else None
            if kind in boundary_kinds:
                return True
        return False

    def _remove_live_free_edges(self):
        obj = getattr(self, "free_edge_obj", None)
        if obj is not None:
            try:
                mesh = obj.data
                bpy.data.objects.remove(obj, do_unlink=True)
                if mesh and mesh.users == 0:
                    bpy.data.meshes.remove(mesh)
            except Exception as exc:
                print(f"[SU Line] remove live edges skipped: {type(exc).__name__}: {exc}")
        self.free_edge_obj = None

    def _world_tuple(self, point):
        p = Vector(point)
        return (float(p.x), float(p.y), float(p.z))

    def _segment_record(self, points):
        pts = [self._world_tuple(p) for p in points or []]
        return {"points": pts} if len(pts) >= 2 else None

    def _bezier_sample_points(self, mw, p0, h0, h1, p3, samples=PROFILE_CURVE_SAMPLES):
        out = []
        count = max(2, int(samples))
        for i in range(count + 1):
            t = i / count
            u = 1.0 - t
            p = (
                p0 * (u ** 3)
                + h0 * (3.0 * u * u * t)
                + h1 * (3.0 * u * t * t)
                + p3 * (t ** 3)
            )
            out.append(mw @ p)
        return out

    def _curve_profile_segments(self, obj):
        if obj is None or getattr(obj, "type", None) != 'CURVE':
            return []
        out = []
        mw = obj.matrix_world
        data = getattr(obj, "data", None)
        for sp in getattr(data, "splines", []) or []:
            try:
                if sp.type == 'BEZIER':
                    points = list(sp.bezier_points)
                    if len(points) < 2:
                        continue
                    pairs = [(points[i], points[i + 1]) for i in range(len(points) - 1)]
                    if getattr(sp, "use_cyclic_u", False) and len(points) > 2:
                        pairs.append((points[-1], points[0]))
                    for a, b in pairs:
                        rec = self._segment_record(self._bezier_sample_points(
                            mw,
                            a.co,
                            a.handle_right,
                            b.handle_left,
                            b.co,
                        ))
                        if rec:
                            out.append(rec)
                elif sp.type in {'POLY', 'NURBS'}:
                    pts = [mw @ Vector((p.co.x, p.co.y, p.co.z)) for p in sp.points]
                    if len(pts) < 2:
                        continue
                    for i in range(len(pts) - 1):
                        rec = self._segment_record([pts[i], pts[i + 1]])
                        if rec:
                            out.append(rec)
                    if getattr(sp, "use_cyclic_u", False) and len(pts) > 2:
                        rec = self._segment_record([pts[-1], pts[0]])
                        if rec:
                            out.append(rec)
            except Exception:
                continue
        return out

    def _mesh_profile_segments(self, obj):
        if obj is None or getattr(obj, "type", None) != 'MESH':
            return []
        data = getattr(obj, "data", None)
        if data is None:
            return []
        # Only use loose-edge helper meshes.  Filled faces and solids may have
        # many edges that should not participate in this profile auto-fill pass.
        try:
            if len(data.polygons) > 0:
                return []
        except Exception:
            return []
        out = []
        mw = obj.matrix_world
        verts = getattr(data, "vertices", [])
        for edge in getattr(data, "edges", []) or []:
            try:
                a = mw @ verts[edge.vertices[0]].co
                b = mw @ verts[edge.vertices[1]].co
                rec = self._segment_record([a, b])
                if rec:
                    out.append(rec)
            except Exception:
                continue
        return out

    def _collect_existing_profile_segments(self, context):
        segments = []

        # Include earlier segments drawn in the same Line-tool session, but not
        # the segment currently being tested.
        for item in list(getattr(self, "free_segments", []))[:-1]:
            try:
                rec = self._segment_record([item[0], item[1]])
                if rec:
                    segments.append(rec)
            except Exception:
                pass

        live_obj = getattr(self, "free_edge_obj", None)
        try:
            objects = list(getattr(context, "visible_objects", []) or [])
        except Exception:
            objects = []
        if not objects:
            try:
                objects = list(getattr(context.scene, "objects", []) or [])
            except Exception:
                objects = []

        for obj in objects:
            if obj is None or obj is live_obj:
                continue
            try:
                if obj.hide_get() or getattr(obj, "hide_viewport", False):
                    continue
            except Exception:
                pass
            if getattr(obj, "type", None) == 'MESH':
                segments.extend(self._mesh_profile_segments(obj))
            elif getattr(obj, "type", None) == 'CURVE':
                segments.extend(self._curve_profile_segments(obj))
        return segments

    def _try_create_face_from_existing_profile(self, context, start, end):
        start_snap = self.point_snaps[-1] if self.point_snaps else None
        end_snap = self.snap_result
        snap_kinds = {getattr(start_snap, "kind", None), getattr(end_snap, "kind", None)}
        # Keep this conservative: the user is explicitly connecting endpoints.
        if "ENDPOINT" not in snap_kinds:
            return False, ""
        try:
            segments = self._collect_existing_profile_segments(context)
            loop = find_closed_profile_points(
                self._world_tuple(start),
                self._world_tuple(end),
                segments,
                tolerance=PROFILE_LOOP_TOL,
            )
        except Exception as exc:
            print(f"[SU Line] profile loop search skipped: {type(exc).__name__}: {exc}")
            return False, ""
        if not loop:
            return False, ""
        try:
            ok = create_face_from_vertices(context, [Vector(p) for p in loop])
        except Exception as exc:
            print(f"[SU Line] profile face create skipped: {type(exc).__name__}: {exc}")
            ok = False
        if ok:
            return True, "宸插熀浜庢棦鏈夎竟/寮х嚎鑷姩灏侀潰"
        return False, ""

    def _update_live_free_edges(self, context):
        """Create or refresh the visible loose-edge object for free lines.

        This makes a two-click free-space line real immediately while still
        allowing continuous drawing.  The object is deliberately reused so
        additional clicks extend the same SU_Edges object rather than leaving
        duplicates behind.
        """
        segments = []
        for item in getattr(self, "free_segments", []):
            if len(item) >= 2:
                segments.append((Vector(item[0]), Vector(item[1])))
        if not segments:
            self._remove_live_free_edges()
            return False

        obj = getattr(self, "free_edge_obj", None)
        if obj is None or obj.name not in bpy.data.objects:
            mesh_data = bpy.data.meshes.new("SU_Edges")
            obj = bpy.data.objects.new("SU_Edges", mesh_data)
            context.collection.objects.link(obj)
            self.free_edge_obj = obj
        else:
            mesh_data = obj.data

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
            for a, b in segments:
                va = get_vert(a)
                vb = get_vert(b)
                if va != vb:
                    try:
                        bm.edges.new((va, vb))
                    except ValueError:
                        pass
            mesh_data.clear_geometry()
            bm.to_mesh(mesh_data)
            mesh_data.update()
        finally:
            bm.free()
        return True

    def _finish_open_chain(self, context):
        if not getattr(self, "_su_tx_active", False):
            def _run():
                self._su_tx_active = True
                try:
                    if hasattr(self, "fsm"):
                        self.fsm.transition_to(STATE_CONFIRMING)
                    return self._finish_open_chain(context)
                finally:
                    self._su_tx_active = False
            return safe_execute("SU Line Finish Chain", _run)

        if len(self.points) < 2:
            self.reset_tool(context)
            return

        # V8 safety: if the stored point chain is already closed, first try to
        # cut it into the existing face. If that fails, preserve the stable V5
        # fallback and create a standalone SU_Face.
        if len(self.points) >= 4 and (Vector(self.points[0]) - Vector(self.points[-1])).length <= CLOSE_WORLD_TOL:
            closed = [Vector(p) for p in self.points[:-1]]
            self._remove_live_free_edges()
            loop_done, loop_label = self._try_commit_closed_loop_to_existing_face(context, closed)

            if loop_done:
                print(f"[SU Line] finish closed loop topology: {loop_label}")
            else:
                ok = create_face_from_vertices(context, self.points)
                print(f"[SU Line] finish closed face create: {ok}")
            self.reset_tool(context)
            return

        # V7: delayed topology pass. This preserves closed-profile drawing while
        # still allowing a single open line on a face to split that face when the
        # user presses Enter to finish the chain.
        remaining_free = []
        any_topology = False
        for item in self.free_segments:
            if len(item) == 4:
                a, b, s_snap, e_snap = item
            else:
                a, b = item
                s_snap = e_snap = None

            done = False
            if try_commit_line_to_existing_mesh is not None:
                try:
                    done, label = try_commit_line_to_existing_mesh(
                        context=context,
                        start_world=a,
                        end_world=b,
                        start_snap=s_snap,
                        end_snap=e_snap,
                    )
                except Exception as exc:
                    print(f"[SU Line] delayed topology skipped: {type(exc).__name__}: {exc}")
                    done = False
            if done:
                any_topology = True
                self.has_topology_commits = True
            else:
                remaining_free.append((Vector(a), Vector(b)))

        if remaining_free:
            # Pure free-space chain was already written live as SU_Edges while
            # drawing, so Enter should finish the tool without duplicating edges.
            if not self.has_topology_commits and len(remaining_free) == len(self.points) - 1:
                self._update_live_free_edges(context)
            else:
                # Mixed topology/free chain: remove the live object because some
                # delayed segments may have been consumed by topology splitting,
                # then write only the segments that truly remain free.
                self._remove_live_free_edges()
                self._commit_free_segments(context, remaining_free)
        elif any_topology:
            # All free preview segments were consumed by existing-mesh topology.
            self._remove_live_free_edges()

        self.reset_tool(context)
        # reset_tool clears state; a pure free-space SU_Edges object remains in
        # the scene intentionally.

    def _commit_free_segments(self, context, segments=None):
        """Write non-topology segments as one loose-edge mesh.

        This prevents duplicates when a chain mixes existing-face splits and free
        space line segments.
        """
        segments = list(segments) if segments is not None else list(self.free_segments)
        if not segments:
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
            for a, b in segments:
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
            snap_color = getattr(self.snap_result, "color", None) if self.snap_result is not None else None
            self._draw_marker(context, self.current_point, self.axis_color or snap_color or POINT_COLOR)

    def draw_overlay_2d(self, context):
        if not hasattr(self, "renderer"):
            return

        lines = []
        if self.points and self.current_point is not None:
            dist_m = (self.current_point - self.points[-1]).length
            if self.num_input.is_active and self.num_input.buffer:
                lines.append(f"长度: {self.num_input.buffer}")
            else:
                label = format_length_value(dist_m, context, precision=0) if format_length_value else f"{dist_m * 1000.0:.0f}mm"
                lines.append(f"长度: {label}")

        if self.topology_label:
            lines.append(f"拓扑: {self.topology_label}")
        if self.snap_label:
            lines.append(f"推理: {self.snap_label}")
        elif self.axis_label:
            lines.append(f"推理: {self.axis_label}")

        if lines:
            length_value = None
            if self.points and self.current_point is not None:
                if self.num_input.is_active and self.num_input.buffer:
                    length_value = self.num_input.buffer
                else:
                    length_value = format_length_value((self.current_point - self.points[-1]).length, context, precision=0) if format_length_value else f"{(self.current_point - self.points[-1]).length * 1000.0:.0f}mm"
            if length_value:
                hints = []
                if self.topology_label:
                    hints.append(f"拓扑: {self.topology_label}")
                if self.snap_label:
                    hints.append(f"推理: {self.snap_label}")
                elif self.axis_label:
                    hints.append(f"推理: {self.axis_label}")
                draw_measurement_hud(self.renderer, "线段长度", length_value, *hints, value_color=HUD_DISTANCE_COLOR)
            else:
                self.renderer.draw_text("  |  ".join(lines), x=40, y=40, font_size=22, color=(1.0, 1.0, 0.0, 1.0))
        label = None
        if self.close_loop_ready:
            label = "闭合"
        elif self.snap_result is not None:
            # Pass the full SnapResult so the mouse-side text uses the same
            # color as the snap marker, matching Move tool feedback.
            label = self.snap_result
        elif self.axis_label:
            label = self.axis_label
        if label:
            draw_snap_mouse_label(self.renderer, label, mouse_x=getattr(self, "mouse_x", 40), mouse_y=getattr(self, "mouse_y", 80))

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
