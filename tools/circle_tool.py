
# su_modeling_mode/tools/snap_circle_tool.py
# -*- coding: utf-8 -*-
"""
SU Circle Tool V7 - Snap Merged

V25 更新：正式圆/多边形工具已合并统一吸附逻辑。

- 建模逻辑对齐原“圆/多边形工具”；
- 吸附能力只作为增强，不改变圆工具的核心交互逻辑。

交互逻辑：
1. 激活工具后 HUD 立即显示“段数输入”；
2. 如果不输入段数，直接点击圆心，使用默认 32 段；
3. 如果输入段数，按 Enter 确认段数，然后点击圆心；
4. 点击圆心后：
   - 鼠标拖拽半径点；
   - 或直接键盘输入半径，Enter 确认；
5. 半径点支持统一吸附；
6. 圆工具和多边形工具本质一致：
   - 3 段 = 三角形；
   - 4 段 = 四边形；
   - 6 段 = 六边形；
   - 32 段 = 近似圆；
7. 第一点击如果命中 Mesh 面，圆落在该面平面；
8. 点击空白则落在世界 XY 平面；
9. 生成独立 Mesh 面；
10. 生成后 Origin 自动移到几何中心。

键盘：
- 数字：输入段数或半径；
- Enter：确认当前输入 / 创建圆；
- Backspace：删除输入或取消当前圆；
- ESC：由 base_tool 处理退出；
- + / -：在没有输入数字时调整段数。

说明：
- 本工具仍是“吸附版测试工具”；
- 不切入已有面；
- 后续会把吸附逻辑合并回正式 circle_tool。
"""

import math
import bpy
from mathutils import Vector
from bpy_extras.view3d_utils import (
    region_2d_to_origin_3d,
    region_2d_to_vector_3d,
)

from .base_tool import SUBaseTool
from ..core.overlay_renderer import GhostRenderer
try:
    from ..preferences import parse_length_value, format_length_value
except Exception:
    parse_length_value = None
    format_length_value = None
from ..core.snap_engine import make_default_snap_engine, snap_color_for_candidate
from ..core.hud import draw_snap_mouse_label, draw_measurement_hud, HUD_DISTANCE_COLOR


DEFAULT_SEGMENTS = 32
MIN_SEGMENTS = 3
MAX_SEGMENTS = 256
MIN_RADIUS = 0.0005


class SUCircleTool(SUBaseTool):
    bl_idname = "su_mode.circle_tool"
    bl_label = "SU Circle / Polygon Tool"

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def on_invoke(self, context, event):
        self.renderer = GhostRenderer()
        self.snap_engine = make_default_snap_engine(context, pixel_radius=30.0)

        # stage:
        # 0 = 段数可选输入 / 等待圆心
        # 1 = 等待半径点 / 半径输入
        self.stage = 0

        self.segments = DEFAULT_SEGMENTS
        self.segment_input = ""
        self.radius_input = ""

        self.center = None
        self.radius_point = None
        self.radius = 0.0
        self.preview_points = []
        self.current_snap = None
        self.mouse_x = getattr(event, "mouse_region_x", 40)
        self.mouse_y = getattr(event, "mouse_region_y", 80)

        self.plane_origin = None
        self.plane_n = Vector((0, 0, 1))
        self.plane_u = Vector((1, 0, 0))
        self.plane_v = Vector((0, 1, 0))

        context.workspace.status_text_set(
            f"圆/多边形：输入段数后 Enter，或直接点击圆心 | 默认 {self.segments} 段"
        )

        self._redraw(context)
        print("[SU Circle] invoked")
        return True

    # ------------------------------------------------------------------
    # Redraw
    # ------------------------------------------------------------------

    def _redraw(self, context):
        try:
            if context.area:
                context.area.tag_redraw()
            for area in context.screen.areas:
                if area.type == "VIEW_3D":
                    area.tag_redraw()
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Input helpers
    # ------------------------------------------------------------------

    def _event_char(self, event):
        """
        兼容数字键、小键盘数字、小数点。
        """
        if event.type in {
            "ZERO", "ONE", "TWO", "THREE", "FOUR",
            "FIVE", "SIX", "SEVEN", "EIGHT", "NINE"
        }:
            return {
                "ZERO": "0",
                "ONE": "1",
                "TWO": "2",
                "THREE": "3",
                "FOUR": "4",
                "FIVE": "5",
                "SIX": "6",
                "SEVEN": "7",
                "EIGHT": "8",
                "NINE": "9",
            }[event.type]

        if event.type in {
            "NUMPAD_0", "NUMPAD_1", "NUMPAD_2", "NUMPAD_3", "NUMPAD_4",
            "NUMPAD_5", "NUMPAD_6", "NUMPAD_7", "NUMPAD_8", "NUMPAD_9"
        }:
            return event.type.replace("NUMPAD_", "")

        if event.type in {"PERIOD", "NUMPAD_PERIOD"}:
            return "."

        if event.type in {"MINUS", "NUMPAD_MINUS"}:
            return "-"
        if event.type == "M":
            return "m"
        if event.type == "C":
            return "c"

        return None

    def _append_numeric_input(self, ch):
        if self.stage == 0:
            # 段数只允许整数正数，忽略小数点和负号。
            if ch and ch.isdigit():
                self.segment_input += ch
                try:
                    value = int(self.segment_input)
                    self.segments = max(MIN_SEGMENTS, min(MAX_SEGMENTS, value))
                except Exception:
                    pass
                return True
            return False

        if self.stage == 1:
            if ch is None:
                return False

            if ch == "-":
                if not self.radius_input:
                    self.radius_input = "-"
                    return True
                return False

            if ch == ".":
                if "." not in self.radius_input:
                    if not self.radius_input or self.radius_input == "-":
                        self.radius_input += "0."
                    else:
                        self.radius_input += "."
                    return True
                return False

            if ch.isdigit() or ch in {"m", "c"}:
                self.radius_input += ch
                return True

        return False

    def _backspace_input(self):
        if self.stage == 0:
            if self.segment_input:
                self.segment_input = self.segment_input[:-1]
                if self.segment_input:
                    try:
                        self.segments = max(MIN_SEGMENTS, min(MAX_SEGMENTS, int(self.segment_input)))
                    except Exception:
                        self.segments = DEFAULT_SEGMENTS
                else:
                    self.segments = DEFAULT_SEGMENTS
                return True
            return False

        if self.stage == 1:
            if self.radius_input:
                self.radius_input = self.radius_input[:-1]
                self._update_preview_from_radius_input()
                return True
            return False

        return False

    def _radius_from_input(self):
        if not self.radius_input or self.radius_input in {"-", ".", "-."}:
            return None

        try:
            if parse_length_value is not None:
                parsed = parse_length_value(self.radius_input, context=bpy.context)
                return abs(parsed) if parsed is not None else None
            value = float(self.radius_input)
            return abs(value)
        except Exception:
            return None

    # ------------------------------------------------------------------
    # Ray / plane / snap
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

        u = ref - n * ref.dot(n)

        if u.length < 1e-9:
            u = Vector((1, 0, 0))

        u.normalize()
        v = n.cross(u).normalized()

        return u, v, n

    def _mouse_point(self, context, event, project_to_plane=False):
        self.mouse_x = getattr(event, "mouse_region_x", getattr(self, "mouse_x", 40))
        self.mouse_y = getattr(event, "mouse_region_y", getattr(self, "mouse_y", 80))
        mouse_xy = (self.mouse_x, self.mouse_y)
        self.current_snap = self.snap_engine.find_nearest(context, mouse_xy)

        if self.current_snap:
            p = self.current_snap.world.copy()
            return self._project_to_plane(p) if project_to_plane else p

        if project_to_plane:
            return self._project_mouse_to_plane(context, event)

        obj, loc, normal, index = self._ray_cast_scene(context, event)

        if loc is not None:
            return loc.copy()

        return self._intersect_world_xy(context, event)

    # ------------------------------------------------------------------
    # Preview
    # ------------------------------------------------------------------

    def _build_circle_points(self, radius):
        if self.center is None or radius < MIN_RADIUS:
            return []

        pts = []

        for i in range(self.segments + 1):
            a = 2.0 * math.pi * i / self.segments
            p = (
                self.center
                + self.plane_u * (math.cos(a) * radius)
                + self.plane_v * (math.sin(a) * radius)
            )
            pts.append(p)

        return pts

    def _update_preview_from_radius_input(self):
        r = self._radius_from_input()

        if r is None or r < MIN_RADIUS:
            return False

        self.radius = r
        self.radius_point = self.center + self.plane_u * r
        self.preview_points = self._build_circle_points(r)
        return True

    def _update_preview_from_mouse(self, context, event):
        if self.stage != 1 or self.center is None:
            return False

        # 如果正在输入半径，则鼠标不覆盖数字输入的预览。
        if self.radius_input:
            return self._update_preview_from_radius_input()

        p = self._mouse_point(context, event, project_to_plane=True)
        self.radius_point = p.copy()
        self.radius = (self.radius_point - self.center).length
        self.preview_points = self._build_circle_points(self.radius)

        return True

    # ------------------------------------------------------------------
    # Object creation
    # ------------------------------------------------------------------

    def _center_origin(self, obj):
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
                v.co = inv_new @ (old_mw @ v.co)

            obj.matrix_world = new_mw
            obj.data.update()
            return True
        except Exception as e:
            print(f"[SU Circle] center origin failed: {e}")
            return False

    def _create_circle(self, context):
        if self.center is None:
            return None

        # 优先使用数字半径，否则用鼠标半径。
        r_input = self._radius_from_input()

        if r_input is not None:
            radius = r_input
        else:
            radius = self.radius

        if radius < MIN_RADIUS:
            context.workspace.status_text_set("圆/多边形：半径太小")
            return None

        verts = []

        for i in range(self.segments):
            a = 2.0 * math.pi * i / self.segments
            verts.append(
                self.center
                + self.plane_u * (math.cos(a) * radius)
                + self.plane_v * (math.sin(a) * radius)
            )

        mesh = bpy.data.meshes.new("SU_Circle_Mesh")
        obj = bpy.data.objects.new("SU_Circle", mesh)
        context.collection.objects.link(obj)

        mesh.from_pydata([tuple(v) for v in verts], [], [tuple(range(self.segments))])
        mesh.update()

        self._center_origin(obj)

        try:
            bpy.ops.object.select_all(action='DESELECT')
            obj.select_set(True)
            context.view_layer.objects.active = obj
            bpy.ops.ed.undo_push(message="SU Circle")
        except Exception:
            pass

        print(f"[SU Circle] created segments={self.segments}, radius={radius:.6f}")
        return obj

    # ------------------------------------------------------------------
    # Workflow
    # ------------------------------------------------------------------

    def _confirm_segments_if_needed(self, context):
        if self.segment_input:
            try:
                value = int(self.segment_input)
                self.segments = max(MIN_SEGMENTS, min(MAX_SEGMENTS, value))
            except Exception:
                self.segments = DEFAULT_SEGMENTS

        self.segment_input = ""

        context.workspace.status_text_set(
            f"圆/多边形：段数 {self.segments}，点击圆心"
        )
        return True

    def _begin_center(self, context, event):
        # 如果用户尚未按 Enter 但直接点击，则直接使用当前段数。
        p = self._mouse_point(context, event, project_to_plane=False)
        self.center = p.copy()

        obj, loc, normal, index = self._ray_cast_scene(context, event)

        if loc is not None and normal is not None:
            self.plane_origin = self.center.copy()
            self.plane_u, self.plane_v, self.plane_n = self._make_basis(normal)
        else:
            self.plane_origin = self.center.copy()
            self.plane_u = Vector((1, 0, 0))
            self.plane_v = Vector((0, 1, 0))
            self.plane_n = Vector((0, 0, 1))

        self.stage = 1
        self.radius_input = ""
        self.radius = 0.0
        self.radius_point = None
        self.preview_points = []

        context.workspace.status_text_set(
            f"圆/多边形：拖拽/点击半径点，或输入半径 Enter | 段数 {self.segments}"
        )
        return True

    def _finish_circle(self, context, event=None):
        if event is not None and not self.radius_input:
            self._update_preview_from_mouse(context, event)
        elif self.radius_input:
            self._update_preview_from_radius_input()

        obj = self._create_circle(context)

        # 创建后继续保持工具可用，回到段数输入/圆心状态。
        self.stage = 0
        self.center = None
        self.radius_point = None
        self.radius = 0.0
        self.radius_input = ""
        self.segment_input = ""
        self.preview_points = []
        self.current_snap = None
        self.plane_origin = None

        context.workspace.status_text_set(
            f"圆/多边形：输入段数后 Enter，或直接点击圆心 | 默认 {self.segments} 段"
        )

        return obj is not None

    def _cancel_current(self, context):
        if self.stage == 1:
            self.stage = 0
            self.center = None
            self.radius_point = None
            self.radius = 0.0
            self.radius_input = ""
            self.preview_points = []
            self.plane_origin = None
            context.workspace.status_text_set("圆/多边形：已取消当前圆，点击圆心")
        else:
            self.segment_input = ""
            self.segments = DEFAULT_SEGMENTS
            context.workspace.status_text_set(f"圆/多边形：已重置段数，默认 {self.segments}")

    # ------------------------------------------------------------------
    # Modal
    # ------------------------------------------------------------------

    def on_modal(self, context, event):
        if event.value == "PRESS":
            ch = self._event_char(event)

            if ch is not None:
                # stage 0 中，- 仍然用于减少段数，不作为段数输入。
                if self.stage == 0 and ch == "-":
                    if not self.segment_input:
                        self.segments = max(MIN_SEGMENTS, self.segments - 1)
                        context.workspace.status_text_set(f"圆/多边形：段数 {self.segments}")
                        self._redraw(context)
                        return {'RUNNING_MODAL'}

                if self._append_numeric_input(ch):
                    if self.stage == 0:
                        context.workspace.status_text_set(
                            f"圆/多边形：段数输入 {self.segment_input} | Enter确认，或点击圆心"
                        )
                    else:
                        self._update_preview_from_radius_input()
                        context.workspace.status_text_set(
                            f"圆/多边形：半径输入 {self.radius_input} | Enter创建"
                        )

                    self._redraw(context)
                    return {'RUNNING_MODAL'}

            if event.type in {"PLUS", "NUMPAD_PLUS", "EQUAL"} and self.stage == 0 and not self.segment_input:
                self.segments = min(MAX_SEGMENTS, self.segments + 1)
                context.workspace.status_text_set(f"圆/多边形：段数 {self.segments}")
                self._redraw(context)
                return {'RUNNING_MODAL'}

            if event.type in {"RET", "NUMPAD_ENTER"}:
                if self.stage == 0:
                    self._confirm_segments_if_needed(context)
                else:
                    self._finish_circle(context, event=None)

                self._redraw(context)
                return {'RUNNING_MODAL'}

            if event.type == "BACK_SPACE":
                if not self._backspace_input():
                    self._cancel_current(context)

                self._redraw(context)
                return {'RUNNING_MODAL'}

        if event.type == "MOUSEMOVE":
            if self.stage == 0:
                self._mouse_point(context, event, project_to_plane=False)
            else:
                self._update_preview_from_mouse(context, event)

            self._redraw(context)
            return {'RUNNING_MODAL'}

        return {'RUNNING_MODAL'}

    def on_confirm(self, context, event):
        if self.stage == 0:
            # 直接点击圆心时，如果 segment_input 有内容，也立即采用。
            self._confirm_segments_if_needed(context)
            self._begin_center(context, event)
        else:
            self._finish_circle(context, event)

        self._redraw(context)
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

    def draw_overlay_3d(self, context):
        if not hasattr(self, "renderer"):
            return

        if self.center is not None:
            self._draw_cross(
                self.center,
                size=0.065,
                color=(1.0, 0.85, 0.1, 1.0),
                width=3.0
            )

        if self.preview_points:
            self.renderer.draw_2d_lines(
                self.preview_points,
                color=(0.15, 1.0, 1.0, 1.0),
                line_width=3.5
            )

            if self.radius_point is not None:
                self.renderer.draw_2d_lines(
                    [self.center, self.radius_point],
                    color=(1.0, 0.85, 0.1, 0.55),
                    line_width=1.5
                )

        if self.current_snap:
            p = self.current_snap.world.copy()

            if self.stage == 1 and self.plane_origin is not None:
                p = self._project_to_plane(p)

            self._draw_cross(
                p,
                size=0.08,
                color=snap_color_for_candidate(self.current_snap),
                width=4.0
            )

    def draw_overlay_2d(self, context):
        if not hasattr(self, "renderer"):
            return

        if self.stage == 0:
            if self.segment_input:
                text = f"圆/多边形工具 | 段数输入：{self.segment_input} | Enter确认 / 点击圆心"
            else:
                text = f"圆/多边形工具 | 段数：{self.segments} | 输入段数或点击圆心"
        else:
            if self.radius_input:
                text = f"圆/多边形工具 | 半径输入：{self.radius_input} | Enter创建"
            else:
                text = f"圆/多边形工具 | 拖拽/点击半径点 | 段数：{self.segments}"

            if self.radius >= MIN_RADIUS:
                label = format_length_value(self.radius, context, precision=0) if format_length_value else f"{self.radius:.4f}m"
                text += f" | R={label}"

        if self.current_snap:
            text += f" | {self.current_snap.display_label()}"

        if self.stage != 0:
            if self.radius_input:
                draw_measurement_hud(self.renderer, "圆半径", self.radius_input, f"段数 {self.segments}", "Enter创建", value_color=HUD_DISTANCE_COLOR)
            elif self.radius >= MIN_RADIUS:
                label = format_length_value(self.radius, context, precision=0) if format_length_value else f"{self.radius:.4f}m"
                draw_measurement_hud(self.renderer, "圆半径", label, f"段数 {self.segments}", "拖拽/点击半径点", value_color=HUD_DISTANCE_COLOR)
            else:
                self.renderer.draw_text(
                    text,
                    x=40,
                    y=40,
                    font_size=22,
                    color=(1.0, 1.0, 0.0, 1.0)
                )
        else:
            self.renderer.draw_text(
                text,
                x=40,
                y=40,
                font_size=22,
                color=(1.0, 1.0, 0.0, 1.0)
            )
        if self.current_snap:
            draw_snap_mouse_label(self.renderer, self.current_snap, mouse_x=getattr(self, "mouse_x", 40), mouse_y=getattr(self, "mouse_y", 80))


def register():
    bpy.utils.register_class(SUCircleTool)


def unregister():
    bpy.utils.unregister_class(SUCircleTool)
