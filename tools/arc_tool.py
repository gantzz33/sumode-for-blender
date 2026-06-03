
# su_modeling_mode/tools/arc_tool.py
# -*- coding: utf-8 -*-
"""
SU Arc Tool V12 - Registration Compile Fixed

V39 更新：
- 恢复真实特殊点自动吸附与高亮；
- Z 轴推理作为补充，不覆盖真实顶点/端点/中点/面中心；
- 增大圆弧专用吸附半径；
- 修复 V38 特殊点附近无自动吸附和无高亮的问题。

吸附圆弧工具：
- 使用统一吸附引擎；
- 不替换现有 arc_tool；
- 创建 Blender 原生 Bezier Curve；
- 支持连续追加弧段；
- 起点/终点/控制点都支持吸附；
- 最后一段靠近首点会高亮并吸附闭合；
- 完成后才把 Origin 移到曲线几何中心。
"""

import bpy
from mathutils import Vector
from bpy_extras.view3d_utils import region_2d_to_origin_3d, region_2d_to_vector_3d, location_3d_to_region_2d

from .base_tool import SUBaseTool
from ..core.overlay_renderer import GhostRenderer
from ..core.snap_engine import make_default_snap_engine, snap_color_for_candidate
from ..core.hud import draw_snap_mouse_label


MIN_LENGTH = 0.0005
SNAP_CLOSE_DISTANCE = 0.15
DEFAULT_RESOLUTION = 24


class SUArcTool(SUBaseTool):
    bl_idname = "su_mode.arc_tool"
    bl_label = "SU Arc Tool"

    def on_invoke(self, context, event):
        self.renderer = GhostRenderer()
        self.snap_engine = make_default_snap_engine(context, pixel_radius=52.0)

        self.stage = 0
        self.resolution = DEFAULT_RESOLUTION
        self.curve_obj = None
        self.curve_data = None
        self.spline = None
        self.first_start = None
        self.current_start = None
        self.start = None
        self.end = None
        self.control = None
        self.preview = []
        self.current_snap = None
        self.mouse_x = getattr(event, "mouse_region_x", 40)
        self.mouse_y = getattr(event, "mouse_region_y", 80)
        self.close_snap_active = False

        self.plane_origin = None
        self.plane_n = Vector((0, 0, 1))
        self.plane_u = Vector((1, 0, 0))
        self.plane_v = Vector((0, 1, 0))

        context.workspace.status_text_set("圆弧：点击起点")
        self._redraw(context)
        print("[SU Arc] invoked")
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
            return None, None, None, -1
        if hit:
            if obj and obj.type == "MESH" and index >= 0:
                try:
                    n = (obj.matrix_world.to_3x3() @ obj.data.polygons[index].normal).normalized()
                    return obj, loc.copy(), n, index
                except Exception:
                    pass
            return obj, loc.copy(), normal.normalized(), index
        return None, None, None, -1

    def _intersect_world_xy(self, context, event):
        ro, rd = self._ray_from_mouse(context, event)
        den = rd.z
        if abs(den) < 1e-9:
            return ro + rd * 10.0
        return ro + rd * (-ro.z / den)

    def _project_to_plane(self, p):
        if self.plane_origin is None:
            return p
        d = (p - self.plane_origin).dot(self.plane_n)
        return p - self.plane_n * d

    def _project_mouse_to_plane(self, context, event):
        if self.plane_origin is None:
            return self._intersect_world_xy(context, event)
        ro, rd = self._ray_from_mouse(context, event)
        den = rd.dot(self.plane_n)
        if abs(den) < 1e-9:
            return self.plane_origin.copy()
        t = (self.plane_origin - ro).dot(self.plane_n) / den
        return ro + rd * t

    def _make_basis(self, normal):
        n = normal.normalized() if normal and normal.length > 1e-9 else Vector((0, 0, 1))
        ref = Vector((1, 0, 0))
        if abs(ref.dot(n)) > 0.95:
            ref = Vector((0, 1, 0))
        u = (ref - n * ref.dot(n)).normalized()
        v = n.cross(u).normalized()
        return u, v, n

    def _mouse_point(self, context, event, project=True):
        mouse_xy = (event.mouse_region_x, event.mouse_region_y)
        self.current_snap = self.snap_engine.find_nearest(context, mouse_xy)
        self.current_snap = self._prefer_real_snap_or_z_assist_v39(context, mouse_xy, self.current_snap)
        if self.current_snap:
            p = self.current_snap.world.copy()
            return self._project_to_plane(p) if project else p
        if project:
            return self._project_mouse_to_plane(context, event)
        obj, loc, normal, idx = self._ray_cast_scene(context, event)
        return loc.copy() if loc else self._intersect_world_xy(context, event)

    def _quad_handles(self, p0, p1, p2):
        h0 = p0 + (p1 - p0) * (2.0 / 3.0)
        h1 = p2 + (p1 - p2) * (2.0 / 3.0)
        return h0, h1

    def _bezier_point(self, p0, h0, h1, p3, t):
        u = 1.0 - t
        return p0 * u**3 + h0 * (3*u*u*t) + h1 * (3*u*t*t) + p3 * t**3

    def _update_preview(self, context, event):
        if self.stage == 1:
            p = self._mouse_point(context, event, project=True)
            self.close_snap_active = False
            if self.first_start is not None and self.curve_obj is not None and (p - self.first_start).length <= SNAP_CLOSE_DISTANCE:
                p = self.first_start.copy()
                self.close_snap_active = True
            self.end = p
            self.preview = [self.start, self.end]
        elif self.stage == 2:
            self.control = self._mouse_point(context, event, project=True)
            h0, h1 = self._quad_handles(self.start, self.control, self.end)
            self.preview = [self._bezier_point(self.start, h0, h1, self.end, i / self.resolution) for i in range(self.resolution + 1)]

    def _ensure_curve(self, context):
        if self.curve_obj and self.curve_obj.name in bpy.data.objects:
            return True
        curve = bpy.data.curves.new("SU_Bezier_Arc_Curve", type='CURVE')
        curve.dimensions = '3D'
        curve.resolution_u = self.resolution
        curve.render_resolution_u = self.resolution
        obj = bpy.data.objects.new("SU_Bezier_Arc", curve)
        context.collection.objects.link(obj)
        self.curve_obj = obj
        self.curve_data = curve
        self.spline = curve.splines.new(type='BEZIER')
        return True

    def _set_bp(self, bp, co):
        bp.co = co
        bp.handle_left_type = 'FREE'
        bp.handle_right_type = 'FREE'
        bp.handle_left = co.copy()
        bp.handle_right = co.copy()

    def _append_segment(self, context):
        if not (self.start and self.end and self.control):
            return False
        if (self.end - self.start).length < MIN_LENGTH:
            return False
        self._ensure_curve(context)
        h0, h1 = self._quad_handles(self.start, self.control, self.end)
        sp = self.spline
        if len(sp.bezier_points) == 1 and self.current_start is not None:
            bp0 = sp.bezier_points[0]
            self._set_bp(bp0, self.start)
            sp.bezier_points.add(1)
            bp1 = sp.bezier_points[1]
            self._set_bp(bp1, self.end)
            bp0.handle_right = h0
            bp0.handle_left = self.start - (h0 - self.start)
            bp1.handle_left = h1
            bp1.handle_right = self.end + (self.end - h1)
        else:
            prev = sp.bezier_points[-1]
            prev.co = self.start
            sp.bezier_points.add(1)
            new = sp.bezier_points[-1]
            self._set_bp(new, self.end)
            prev.handle_right = h0
            if (prev.handle_left - prev.co).length < 1e-9:
                prev.handle_left = prev.co - (h0 - prev.co)
            new.handle_left = h1
            new.handle_right = self.end + (self.end - h1)
        self.current_start = self.end.copy()
        try:
            bpy.ops.object.select_all(action='DESELECT')
            self.curve_obj.select_set(True)
            context.view_layer.objects.active = self.curve_obj
        except Exception:
            pass
        return True

    def _center_origin(self, obj):
        if not obj or obj.type != "CURVE":
            return
        pts = []
        old = obj.matrix_world.copy()
        for sp in obj.data.splines:
            if sp.type == 'BEZIER':
                for bp in sp.bezier_points:
                    pts.extend([old @ bp.co, old @ bp.handle_left, old @ bp.handle_right])
        if not pts:
            return
        mn = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
        mx = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
        center = (mn + mx) * 0.5
        new = old.copy()
        new.translation = center
        inv = new.inverted()
        for sp in obj.data.splines:
            if sp.type == 'BEZIER':
                for bp in sp.bezier_points:
                    bp.co = inv @ (old @ bp.co)
                    bp.handle_left = inv @ (old @ bp.handle_left)
                    bp.handle_right = inv @ (old @ bp.handle_right)
        obj.matrix_world = new
        obj.data.update_tag()

    def _finish_curve(self, context):
        if self.curve_obj:
            self._center_origin(self.curve_obj)
            try:
                bpy.ops.object.select_all(action='DESELECT')
                self.curve_obj.select_set(True)
                context.view_layer.objects.active = self.curve_obj
                bpy.ops.ed.undo_push(message="SU Arc")
            except Exception:
                pass
        self.stage = 0
        self.curve_obj = self.curve_data = self.spline = None
        self.first_start = self.current_start = None
        self.start = self.end = self.control = None
        self.preview = []
        self.close_snap_active = False
        self.plane_origin = None
        context.workspace.status_text_set("圆弧：点击起点")

    def _begin_start(self, context, event):
        p = self._mouse_point(context, event, project=False)
        self.start = p.copy()
        self.current_start = p.copy()
        self.first_start = p.copy()
        obj, loc, normal, idx = self._ray_cast_scene(context, event)
        if loc is not None and normal is not None:
            self.plane_origin = p.copy()
            self.plane_u, self.plane_v, self.plane_n = self._make_basis(normal)
        else:
            self.plane_origin = p.copy()
            self.plane_u, self.plane_v, self.plane_n = Vector((1,0,0)), Vector((0,1,0)), Vector((0,0,1))
        self.stage = 1
        context.workspace.status_text_set("圆弧：点击终点")

    def _begin_end(self, context, event):
        self._update_preview(context, event)
        if (self.end - self.start).length < MIN_LENGTH:
            return
        self.control = (self.start + self.end) * 0.5
        self.stage = 2
        context.workspace.status_text_set("圆弧：移动/点击控制点")

    def _commit_control(self, context, event):
        self._update_preview(context, event)
        if self._append_segment(context):
            if self.close_snap_active:
                self._finish_curve(context)
                return
            self.start = self.current_start.copy()
            self.end = self.control = None
            self.preview = []
            self.stage = 1
            context.workspace.status_text_set("圆弧：继续点击下一段终点 | Enter结束")

    def on_modal(self, context, event):
        if event.value == "PRESS" and event.type in {"RET", "NUMPAD_ENTER"}:
            if self.stage == 2:
                self._commit_control(context, event)
            self._finish_curve(context)
            self._redraw(context)
            return {'RUNNING_MODAL'}
        if event.value == "PRESS" and event.type in {"PLUS", "NUMPAD_PLUS", "EQUAL"}:
            self.resolution = min(128, self.resolution + 1)
            self._redraw(context)
            return {'RUNNING_MODAL'}
        if event.value == "PRESS" and event.type in {"MINUS", "NUMPAD_MINUS"}:
            self.resolution = max(2, self.resolution - 1)
            self._redraw(context)
            return {'RUNNING_MODAL'}
        if event.type == "MOUSEMOVE":
            if self.stage in {1, 2}:
                self._update_preview(context, event)
            else:
                self._mouse_point(context, event, project=False)
            self._redraw(context)
        return {'RUNNING_MODAL'}

    def on_confirm(self, context, event):
        if self.stage == 0:
            self._begin_start(context, event)
        elif self.stage == 1:
            self._begin_end(context, event)
        else:
            self._commit_control(context, event)
        self._redraw(context)
        return False

    def _draw_cross(self, p, size=0.07, color=(0.2,1,0.2,1), width=3):
        self.renderer.draw_2d_lines([p+Vector((-size,0,0)), p+Vector((size,0,0))], color=color, line_width=width)
        self.renderer.draw_2d_lines([p+Vector((0,-size,0)), p+Vector((0,size,0))], color=color, line_width=width)
        self.renderer.draw_2d_lines([p+Vector((0,0,-size)), p+Vector((0,0,size))], color=color, line_width=width)


    # ------------------------------------------------------------------
    # V39 Z-axis assist snapping
    # ------------------------------------------------------------------

    def _screen_distance_to_segment_v39(self, context, mouse_xy, a_world, b_world):
        try:
            a2 = location_3d_to_region_2d(context.region, context.region_data, a_world)
            b2 = location_3d_to_region_2d(context.region, context.region_data, b_world)

            if a2 is None or b2 is None:
                return 1e9, None

            mx, my = float(mouse_xy[0]), float(mouse_xy[1])
            ax, ay = float(a2.x), float(a2.y)
            bx, by = float(b2.x), float(b2.y)

            vx = bx - ax
            vy = by - ay
            wx = mx - ax
            wy = my - ay

            denom = vx * vx + vy * vy
            if denom <= 1e-9:
                return ((mx - ax) ** 2 + (my - ay) ** 2) ** 0.5, a_world.copy()

            t = (wx * vx + wy * vy) / denom
            t = max(0.0, min(1.0, t))

            px = ax + vx * t
            py = ay + vy * t

            dist = ((mx - px) ** 2 + (my - py) ** 2) ** 0.5
            p_world = a_world.lerp(b_world, t)

            return dist, p_world

        except Exception:
            return 1e9, None

    def _z_inference_base_points_v39(self):
        candidates = []

        for attr in (
            "last_point",
            "current_point",
            "start_point",
            "p0",
            "p1",
            "p2",
            "center",
            "arc_start",
        ):
            p = getattr(self, attr, None)
            if p is not None:
                try:
                    candidates.append(p.copy())
                except Exception:
                    pass

        for attr in ("points", "control_points", "curve_points", "click_points"):
            pts = getattr(self, attr, None)
            if pts:
                try:
                    for p in pts:
                        if p is not None:
                            candidates.append(p.copy())
                except Exception:
                    pass

        unique = []
        for p in candidates:
            if not any((p - q).length < 1e-6 for q in unique):
                unique.append(p)

        return unique

    def _find_z_axis_assist_snap_v39(self, context, mouse_xy):
        """
        只在没有真实特殊点命中时作为补充。
        """
        try:
            from types import SimpleNamespace
        except Exception:
            return None

        candidates = self._z_inference_base_points_v39()
        if not candidates:
            return None

        best = None
        best_dist = 1e9
        z_len = 1000.0
        threshold = 22.0

        for base_point in candidates:
            a = base_point + Vector((0.0, 0.0, -z_len))
            b = base_point + Vector((0.0, 0.0, z_len))
            dist, p_world = self._screen_distance_to_segment_v39(context, mouse_xy, a, b)

            if p_world is None:
                continue

            if dist < best_dist:
                best_dist = dist
                best = (base_point, p_world)

        if best is None or best_dist > threshold:
            return None

        base_point, p_world = best
        p_world.x = base_point.x
        p_world.y = base_point.y

        return SimpleNamespace(
            world=p_world.copy(),
            type="Z_AXIS_INFERENCE",
            label="Z轴推理点",
            priority=10,
            display_label=lambda: "Z轴推理点"
        )

    def _prefer_real_snap_or_z_assist_v39(self, context, mouse_xy, real_snap):
        """
        V39：真实特殊点优先。
        只有 real_snap 为空时，才返回 Z 轴推理点。
        """
        if real_snap is not None:
            return real_snap

        return self._find_z_axis_assist_snap_v39(context, mouse_xy)

    def draw_overlay_3d(self, context):
        if not hasattr(self, "renderer"):
            return
        if self.preview:
            col = (0.2,1,0.2,1) if self.close_snap_active else (0.15,1,1,1)
            self.renderer.draw_2d_lines(self.preview, color=col, line_width=3.5)
        if self.first_start is not None:
            self._draw_cross(self.first_start, size=0.08, color=(0.2,1,0.2,1), width=4 if self.close_snap_active else 2.5)
        if self.current_snap:
            p = self.current_snap.world.copy()
            if self.plane_origin is not None:
                p = self._project_to_plane(p)
            self._draw_cross(p, size=0.065, color=snap_color_for_candidate(self.current_snap), width=3.5)

    def draw_overlay_2d(self, context):
        if not hasattr(self, "renderer"):
            return
        stage = ["点击起点", "点击终点", "点击控制点"][self.stage]
        text = f"圆弧工具 | {stage} | 分辨率 {self.resolution}"
        if self.close_snap_active:
            text += " | 已吸附首点，可闭合"
        elif self.current_snap:
            text += f" | {self.current_snap.display_label()}"
        self.renderer.draw_text(text, x=40, y=40, font_size=22, color=(1,1,0,1))
        if self.current_snap and not self.close_snap_active:
            draw_snap_mouse_label(self.renderer, self.current_snap, mouse_x=getattr(self, "mouse_x", 40), mouse_y=getattr(self, "mouse_y", 80))


def register():
    bpy.utils.register_class(SUArcTool)


def unregister():
    bpy.utils.unregister_class(SUArcTool)
