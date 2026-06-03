# su_modeling_mode/core/event_router.py
# -*- coding: utf-8 -*-

import bpy

try:
    from . import su_toolbar
except Exception:
    su_toolbar = None

# 定义 SU Mode 专属快捷键映射
SU_HOTKEYS = {
    'SPACE': ('select', 'su_mode.select_tool'),
    'H': ('pan', 'su_mode.pan_tool'),
    'L': ('line', 'su_mode.line_tool'),
    'R': ('rectangle', 'su_mode.rectangle_tool'),
    'C': ('circle', 'su_mode.circle_tool'),
    'A': ('arc', 'su_mode.arc_tool_panel_button'),
    'P': ('pushpull', 'su_mode.pushpull_tool'),
    'M': ('move', 'su_mode.move_tool'),
    'Q': ('rotate', 'su_mode.rotate_tool'),
    'F': ('offset', 'su_mode.offset_tool'),
    'E': ('eraser', 'su_mode.eraser_tool'),
    'T': ('tape_measure', 'su_mode.tape_measure_tool'),
}

class SU_OT_mode_event_router(bpy.types.Operator):
    bl_idname = "su_mode.event_router"
    bl_label = "SU Mode Event Router"
    bl_description = "常驻后台的快捷键路由器，接管 SU 快捷键"
    bl_options = {'INTERNAL'}

    def invoke(self, context, event):
        if not context.window_manager.get("su_modeling_mode_enabled", False):
            return {'CANCELLED'}

        try:
            if su_toolbar is not None:
                su_toolbar.ensure_handler()
                su_toolbar.tag_redraw(context)
        except Exception:
            pass

        print("[SU EventRouter] Started")
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def modal(self, context, event):
        # 实时检测：如果 SU Mode 被关闭，路由器自动结束
        if not context.window_manager.get("su_modeling_mode_enabled", False):
            try:
                if su_toolbar is not None:
                    su_toolbar.tag_redraw(context)
            except Exception:
                pass
            print("[SU EventRouter] Stopped")
            return {'FINISHED'}

        # The user-configurable one-key SU session toggle must keep working even
        # while the modal router is active.  Check it before normal SU tool
        # hotkeys so a user can choose, for example, F8 or Ctrl+Alt+S and use the
        # same chord to exit the session.
        try:
            from ..workspace import su_keymap
            if su_keymap.event_matches_toggle_shortcut(event, context):
                bpy.ops.su_mode.toggle_workspace_mode()
                return {'FINISHED'}
        except Exception as exc:
            print(f"[SU EventRouter] session toggle skipped: {exc}")

        # SU 浮动工具栏：没有其他工具接管时由路由器处理点击、拖拽、右键自定义。
        try:
            if su_toolbar is not None and su_toolbar.handle_event(context, event):
                return {'RUNNING_MODAL'}
        except Exception as e:
            print(f"[SU EventRouter] toolbar event error: {e}")

        # 只处理按键按下事件
        if event.value == 'PRESS' and event.type in SU_HOTKEYS:
            # 放行组合键，避免破坏 Blender 的 Ctrl+Z (撤销), Shift 等原生操作
            if event.ctrl or event.shift or event.alt or event.oskey:
                return {'PASS_THROUGH'}

            tool_key, op_idname = SU_HOTKEYS[event.type]
            current_tool = context.window_manager.get("su_active_tool", "")
            
            # 如果按下的快捷键不是当前激活的工具，则触发切换
            if current_tool != tool_key:
                try:
                    from ..mode_manager import _invoke_tool_by_idname
                    ok, msg = _invoke_tool_by_idname(context, op_idname, tool_key)
                    if not ok:
                        print(f"[SU EventRouter] 启动 {op_idname} 失败: {msg}")
                except Exception as e:
                    print(f"[SU EventRouter] 路由调用异常: {e}")

            # 无论切换是否成功，吃掉这 9 个核心按键，防止底层触发 Blender 原生功能
            return {'RUNNING_MODAL'}

        return {'PASS_THROUGH'}


def register():
    bpy.utils.register_class(SU_OT_mode_event_router)


def unregister():
    bpy.utils.unregister_class(SU_OT_mode_event_router)