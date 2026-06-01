
# su_modeling_mode/tools/snap_test_tool.py
# -*- coding: utf-8 -*-
"""
V22 更新：统一读取 [测试] 吸附设置工具 的全局吸附开关和半径。

SU Snap Test Tool V1

用途：
- 测试统一吸附引擎 core.snap_engine；
- 鼠标靠近顶点 / 边中点 / 面中心 / 对象原点 / 包围盒中心 / Curve 锚点时显示高亮；
- 点击时在状态栏打印当前吸附点信息；
- 不修改模型。

交互：
1. 点击 [测试] 吸附测试工具；
2. 移动鼠标靠近模型特殊点；
3. HUD 显示吸附类型；
4. 3D 视图高亮该点；
5. 点击确认当前吸附点；
6. ESC / 切换工具退出。

说明：
- V1 是调试工具；
- 后续会把 snap_engine 接入画线、矩形、圆弧、移动、推拉等工具。
"""

import bpy
from mathutils import Vector

from .base_tool import SUBaseTool
from ..core.overlay_renderer import GhostRenderer
from ..core.snap_engine import SUSnapEngine, make_default_snap_engine


class SUSnapTestTool(SUBaseTool):
    bl_idname = "su_mode.snap_test_tool"
    bl_label = "SU Snap Test Tool"

    def on_invoke(self, context, event):
        self.renderer = GhostRenderer()

        self.snap_engine = make_default_snap_engine(context, pixel_radius=28.0)

        self.current_snap = None
        self.mouse_xy = (event.mouse_region_x, event.mouse_region_y)

        context.workspace.status_text_set("吸附测试工具 V1：移动鼠标靠近顶点/中点/面中心/对象中心")

        self._force_redraw(context)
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
    # Modal
    # ------------------------------------------------------------------

    def on_modal(self, context, event):
        if event.type == "MOUSEMOVE":
            self.mouse_xy = (event.mouse_region_x, event.mouse_region_y)
            self.current_snap = self.snap_engine.find_nearest(context, self.mouse_xy)

            if self.current_snap:
                context.workspace.status_text_set(
                    f"吸附测试 V1：{self.current_snap.display_label()} | 距离 {self.current_snap.screen_distance:.1f}px"
                )
            else:
                context.workspace.status_text_set("吸附测试 V1：未吸附")

            self._force_redraw(context)
            return {'RUNNING_MODAL'}

        return {'RUNNING_MODAL'}

    def on_confirm(self, context, event):
        self.mouse_xy = (event.mouse_region_x, event.mouse_region_y)
        self.current_snap = self.snap_engine.find_nearest(context, self.mouse_xy)

        if self.current_snap:
            p = self.current_snap.world
            msg = (
                f"吸附确认：{self.current_snap.display_label()} "
                f"({p.x:.4f}, {p.y:.4f}, {p.z:.4f})"
            )
            context.workspace.status_text_set(msg)
            print(f"[SU SnapTest] {msg}")
        else:
            context.workspace.status_text_set("吸附确认：未找到吸附点")
            print("[SU SnapTest] no snap candidate")

        self._force_redraw(context)
        return False

    # ------------------------------------------------------------------
    # Draw helpers
    # ------------------------------------------------------------------

    def _draw_cross(self, p, size=0.08, color=(0.2, 1.0, 0.2, 1.0), width=3.0):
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

    def _draw_square(self, p, size=0.10, color=(0.2, 1.0, 0.2, 1.0), width=3.0):
        if not hasattr(self, "renderer"):
            return

        pts = [
            p + Vector((-size, -size, 0)),
            p + Vector(( size, -size, 0)),
            p + Vector(( size,  size, 0)),
            p + Vector((-size,  size, 0)),
            p + Vector((-size, -size, 0)),
        ]

        self.renderer.draw_2d_lines(
            pts,
            color=color,
            line_width=width
        )

    # ------------------------------------------------------------------
    # Draw
    # ------------------------------------------------------------------

    def draw_overlay_3d(self, context):
        if not hasattr(self, "renderer"):
            return

        if self.current_snap:
            p = self.current_snap.world
            self._draw_square(p, size=0.085, color=(0.2, 1.0, 0.2, 1.0), width=3.5)
            self._draw_cross(p, size=0.065, color=(0.2, 1.0, 0.2, 1.0), width=3.5)

    def draw_overlay_2d(self, context):
        if not hasattr(self, "renderer"):
            return

        if self.current_snap:
            text = f"吸附测试 V1 | {self.current_snap.display_label()} | {self.current_snap.screen_distance:.1f}px"
        else:
            text = "吸附测试 V1 | 移动鼠标靠近顶点 / 中点 / 面中心 / 对象中心"

        self.renderer.draw_text(
            text,
            x=40,
            y=40,
            font_size=22,
            color=(1.0, 1.0, 0.0, 1.0)
        )


def register():
    bpy.utils.register_class(SUSnapTestTool)


def unregister():
    bpy.utils.unregister_class(SUSnapTestTool)
