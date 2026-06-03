# su_modeling_mode/tools/pan_tool.py
# -*- coding: utf-8 -*-
"""SketchUp-style Pan tool.

In SketchUp, H activates Pan and the left mouse button drags the view.  Blender's
native pan operator already contains the correct region math and keeps user
navigation preferences intact, so this tool delegates the actual drag to
``view3d.move`` while owning the SU shortcut/tool state.
"""

import bpy
from .base_tool import SUBaseTool


class SUPanTool(SUBaseTool):
    bl_idname = "su_mode.pan_tool"
    bl_label = "SU Pan Tool"
    bl_options = {'REGISTER'}
    tool_key = "pan"

    def on_invoke(self, context, event):
        try:
            context.workspace.status_text_set("平移视图：按住鼠标左键拖动 | ESC/右键退出")
        except Exception:
            pass
        return True

    def on_confirm(self, context, event):
        if event.type == 'LEFTMOUSE':
            try:
                bpy.ops.view3d.move('INVOKE_DEFAULT')
            except Exception as exc:
                print(f"[SU Pan] view3d.move failed: {exc}")
        return False

    def on_modal(self, context, event):
        if event.type == 'MOUSEMOVE':
            try:
                context.area.tag_redraw()
            except Exception:
                pass
        return {'RUNNING_MODAL'}

    def draw_overlay_2d(self, context):
        # Keep the viewport uncluttered; status bar carries the instruction.
        pass


def register():
    bpy.utils.register_class(SUPanTool)


def unregister():
    bpy.utils.unregister_class(SUPanTool)
