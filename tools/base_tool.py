# su_modeling_mode/tools/base_tool.py
# -*- coding: utf-8 -*-

import bpy
import uuid

try:
    from ..core import su_toolbar
except Exception:
    su_toolbar = None

SU_ACTIVE_TOOL_KEY = "su_active_tool"
SU_ACTIVE_TOOL_INSTANCE_KEY = "su_active_tool_instance"

_OP_ID_TO_TOOL_KEY = {
    "su_mode.select_tool": "select",
    "su_mode.pan_tool": "pan",
    "su_mode.line_tool": "line",
    "su_mode.rectangle_tool": "rectangle",
    "su_mode.snap_rectangle_tool": "rectangle",
    "su_mode.circle_tool": "circle",
    "su_mode.snap_circle_tool": "circle",
    "su_mode.polygon_tool": "circle",
    "su_mode.arc_tool": "arc",
    "su_mode.snap_arc_tool": "arc",
    "su_mode.pushpull_tool": "pushpull",
    "su_mode.batch_pushpull_tool": "batch_pushpull",
    "su_mode.snap_pushpull_ref_tool": "pushpull",
    "su_mode.move_tool": "move",
    "su_mode.snap_move_tool": "move",
    "su_mode.guide_tool": "guide",
    "su_mode.tape_measure_tool": "tape_measure",
    "su_mode.flip_tool": "flip",
    "su_mode.rotate_tool": "rotate",
    "su_mode.offset_tool": "offset",
    "su_mode.follow_me_tool": "follow_me",
    "su_mode.text3d_tool": "text3d",
    "su_mode.array_tool": "array",
    "su_mode.eraser_tool": "eraser",
    "su_mode.curve_to_mesh_tool": "curve_to_mesh",
    "su_mode.face_fill_tool": "face_fill",
    "su_mode.origin_tool": "origin",
    "su_mode.snap_settings_tool": "snap_settings",
    "su_mode.snap_test_tool": "snap_test",
    "su_mode.mesh_inspect_tool": "mesh_inspect",
    "su_mode.mesh_clean_tool": "mesh_clean",
    "su_mode.auto_repair_tool": "auto_repair",
}

_VALID_TOOL_KEYS = set(_OP_ID_TO_TOOL_KEY.values())

def _tool_key_from_operator(op):
    explicit_key = getattr(op, "tool_key", None)
    if explicit_key:
        explicit_key = str(explicit_key)
        if explicit_key in _VALID_TOOL_KEYS:
            return explicit_key

    bl_idname = str(getattr(op, "bl_idname", "") or "")
    return _OP_ID_TO_TOOL_KEY.get(bl_idname, "")


class SUBaseTool(bpy.types.Operator):
    bl_idname = "su_mode.base_tool"
    bl_label = "SU Base Tool"
    bl_options = {'REGISTER', 'UNDO'}

    _draw_handler_3d = None
    _draw_handler_2d = None
    _timer = None
    _is_cleaned_up = False

    def invoke(self, context, event):
        self._is_cleaned_up = False
        self.instance_id = str(uuid.uuid4())

        tool_key = _tool_key_from_operator(self)
        if tool_key:
            context.window_manager[SU_ACTIVE_TOOL_KEY] = tool_key
        context.window_manager[SU_ACTIVE_TOOL_INSTANCE_KEY] = self.instance_id

        try:
            if self.on_invoke(context, event) is False:
                self.safe_cleanup(context)
                context.window_manager[SU_ACTIVE_TOOL_INSTANCE_KEY] = ""
                context.window_manager[SU_ACTIVE_TOOL_KEY] = ""
                return {'CANCELLED'}

            # 工具自身会设置更具体状态。不要在这里清空状态栏，
            # 否则 Move 等工具刚设置的 Ctrl/复制提示会被立刻覆盖。
            args = (self, context)
            self._draw_handler_3d = bpy.types.SpaceView3D.draw_handler_add(
                self.draw_overlay_3d_wrapper, args, 'WINDOW', 'POST_VIEW'
            )
            self._draw_handler_2d = bpy.types.SpaceView3D.draw_handler_add(
                self.draw_overlay_2d_wrapper, args, 'WINDOW', 'POST_PIXEL'
            )
            context.window_manager.modal_handler_add(self)
            return {'RUNNING_MODAL'}
        except Exception as e:
            print(f"[{self.bl_label}] Invoke 崩溃: {e}")
            self.safe_cleanup(context)
            context.window_manager[SU_ACTIVE_TOOL_INSTANCE_KEY] = ""
            context.window_manager[SU_ACTIVE_TOOL_KEY] = ""
            return {'CANCELLED'}

    def modal(self, context, event):
        # 互斥逻辑：发现自身 ID 已经被新工具顶替，立刻干净退出
        active_instance = context.window_manager.get(SU_ACTIVE_TOOL_INSTANCE_KEY, "")
        if active_instance != self.instance_id:
            self.safe_cleanup(context)
            return {'CANCELLED'}

        try:
            # Keep the configured global SU session shortcut alive while a tool
            # owns modal input.  This lets the same key chord enter and exit SU
            # Mode instead of being swallowed by the active tool.
            try:
                from ..workspace import su_keymap
                if su_keymap.event_matches_toggle_shortcut(event, context):
                    bpy.ops.su_mode.toggle_workspace_mode()
                    self.safe_cleanup(context)
                    return {'CANCELLED'}
            except Exception:
                pass

            # SU 浮动工具栏事件优先处理。按钮点击会切换工具；
            # 标题栏拖拽/右键自定义只消费事件，不打断当前工具。
            try:
                toolbar_result = su_toolbar.handle_event(context, event) if su_toolbar is not None else False
                if toolbar_result:
                    if toolbar_result == "tool":
                        self.safe_cleanup(context)
                        return {'CANCELLED'}
                    return {'RUNNING_MODAL'}
            except Exception:
                pass

            # 穿透逻辑：如果是那 9 个切换工具的快捷键，主动放行给后台的 event_router
            _SU_HOTKEYS = {'SPACE', 'H', 'L', 'R', 'C', 'A', 'P', 'M', 'Q', 'F', 'E', 'T'}
            if event.type in _SU_HOTKEYS and event.value == 'PRESS':
                if not (event.ctrl or event.shift or event.alt or event.oskey):
                    return {'PASS_THROUGH'}

            nav_events = {'MIDDLEMOUSE', 'WHEELUPMOUSE', 'WHEELDOWNMOUSE', 'TRACKPADPAN', 'TRACKPADZOOM'}
            if event.type in nav_events:
                return {'PASS_THROUGH'}

            if event.type in {'ESC', 'RIGHTMOUSE'} and event.value == 'PRESS':
                self.on_cancel(context, event)
                self.safe_cleanup(context)
                context.window_manager[SU_ACTIVE_TOOL_INSTANCE_KEY] = ""
                context.window_manager[SU_ACTIVE_TOOL_KEY] = ""
                return {'CANCELLED'}

            if event.type in {'LEFTMOUSE', 'RET', 'NUMPAD_ENTER'} and event.value in {'PRESS', 'DOUBLE_CLICK'}:
                on_confirm_result = self.on_confirm(context, event)
                if on_confirm_result is True:
                    self.safe_cleanup(context)
                    context.window_manager[SU_ACTIVE_TOOL_INSTANCE_KEY] = ""
                    context.window_manager[SU_ACTIVE_TOOL_KEY] = ""
                    return {'FINISHED'}
                else:
                    return {'RUNNING_MODAL'}

            result = self.on_modal(context, event)
            if result:
                return result
            return {'RUNNING_MODAL'}

        except Exception as e:
            print(f"[{self.bl_label}] Modal 崩溃: {e}")
            self.safe_cleanup(context)
            return {'CANCELLED'}

    def safe_cleanup(self, context):
        if self._is_cleaned_up:
            return
        try:
            if self._draw_handler_3d:
                bpy.types.SpaceView3D.draw_handler_remove(self._draw_handler_3d, 'WINDOW')
                self._draw_handler_3d = None
            if self._draw_handler_2d:
                bpy.types.SpaceView3D.draw_handler_remove(self._draw_handler_2d, 'WINDOW')
                self._draw_handler_2d = None
            if self._timer:
                context.window_manager.event_timer_remove(self._timer)
                self._timer = None
            context.workspace.status_text_set(None)
            self.on_cleanup(context)
            try:
                for area in context.screen.areas:
                    if area.type == 'VIEW_3D':
                        area.tag_redraw()
            except Exception:
                if context.area:
                    context.area.tag_redraw()
            self._is_cleaned_up = True
        except Exception:
            pass

    def _is_active_instance(self, context):
        try:
            return context.window_manager.get(SU_ACTIVE_TOOL_INSTANCE_KEY, "") == getattr(self, "instance_id", "")
        except Exception:
            return False

    def draw_overlay_3d_wrapper(self, op, context):
        try:
            if not self._is_active_instance(context):
                return
            self.draw_overlay_3d(context)
        except Exception:
            pass

    def draw_overlay_2d_wrapper(self, op, context):
        try:
            if not self._is_active_instance(context):
                return
            self.draw_overlay_2d(context)
        except Exception:
            pass

    def on_invoke(self, context, event):
        return True

    def on_modal(self, context, event):
        return {'RUNNING_MODAL'}

    def on_confirm(self, context, event):
        return True

    def on_cancel(self, context, event):
        pass

    def on_cleanup(self, context):
        pass

    def draw_overlay_3d(self, context):
        pass

    def draw_overlay_2d(self, context):
        pass

def register():
    bpy.utils.register_class(SUBaseTool)

def unregister():
    bpy.utils.unregister_class(SUBaseTool)
