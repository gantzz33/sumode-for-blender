# su_modeling_mode/tools/tape_measure_tool.py
# -*- coding: utf-8 -*-
"""SU Tape Measure Tool.

A thin SketchUp-style wrapper around the existing Guide tool.  Blender already
has measurement/annotation capabilities, but this tool keeps the SU workflow:
click a start point, click a target point, read/input the distance, and
optionally create a persistent construction guide.  Ctrl toggles
measure-only/guide-creation exactly like the Guide tool.
"""

import bpy

from .guide_tool import SUGuideTool


class SUTapeMeasureTool(SUGuideTool):
    bl_idname = "su_mode.tape_measure_tool"
    bl_label = "SU Tape Measure Tool"
    bl_description = "SU 风格卷尺：两点测量、输入距离、可创建参考线，Ctrl 切换仅测量"

    def on_invoke(self, context, event):
        ok = super().on_invoke(context, event)
        try:
            context.workspace.status_text_set("卷尺工具：点击起点/边；点击终点测量；Ctrl 切换创建参考线/仅测量")
        except Exception:
            pass
        return ok

    def _update_status(self, context):
        try:
            if getattr(self, "stage", 0) == 0:
                context.workspace.status_text_set("卷尺工具：点击起点/边；Ctrl 切换创建参考线/仅测量")
            else:
                if getattr(self, "guide_mode", "FREE") == "EDGE_OFFSET":
                    context.workspace.status_text_set("卷尺工具：从边拖出平行参考线 | 输入偏移距离 | 点击确认")
                else:
                    context.workspace.status_text_set("卷尺工具：点击目标点或输入距离 | X/Y/Z 锁轴 | 点击确认")
        except Exception:
            super()._update_status(context)

    def draw_overlay_2d(self, context):
        if not hasattr(self, "renderer"):
            return
        # Reuse parent drawing, then the parent HUD text will show current
        # distance/mode.  The dedicated operator gives toolbar/hotkey clarity.
        super().draw_overlay_2d(context)


def register():
    bpy.utils.register_class(SUTapeMeasureTool)


def unregister():
    bpy.utils.unregister_class(SUTapeMeasureTool)
