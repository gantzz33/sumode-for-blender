# -*- coding: utf-8 -*-
"""User-configurable SU session shortcut.

The modal event router still owns the SketchUp-style modeling keys while
SU Mode is active.  This module registers only one global, user-configurable
shortcut that toggles the whole SU session:

1. create/switch to the SU Modeling workspace;
2. enable the SU event router, so L/R/C/P/M/etc. become SU tool shortcuts;
3. press the same shortcut again to exit SU Mode and optionally return to the
   previous workspace.
"""

try:
    import bpy
except Exception:
    bpy = None

addon_keymaps = []

_PREVIOUS_WORKSPACE_KEY = "su_previous_workspace_name"


def _get_prefs(context=None):
    try:
        from ..preferences import get_addon_preferences
        return get_addon_preferences(context)
    except Exception:
        return None


def _shortcut_from_preferences(context=None):
    prefs = _get_prefs(context)
    if prefs is None:
        return {
            "enabled": True,
            "type": "F8",
            "ctrl": False,
            "shift": False,
            "alt": False,
        }
    return {
        "enabled": bool(getattr(prefs, "toggle_shortcut_enabled", True)),
        "type": str(getattr(prefs, "toggle_shortcut_key", "F8") or "F8"),
        "ctrl": bool(getattr(prefs, "toggle_shortcut_ctrl", False)),
        "shift": bool(getattr(prefs, "toggle_shortcut_shift", False)),
        "alt": bool(getattr(prefs, "toggle_shortcut_alt", False)),
    }


def event_matches_toggle_shortcut(event, context=None):
    """Return True when a modal event is the configured SU session toggle."""
    if event is None:
        return False
    if getattr(event, 'value', '') != 'PRESS':
        return False
    shortcut = _shortcut_from_preferences(context)
    if not shortcut.get('enabled', True):
        return False
    if str(getattr(event, 'type', '') or '') != str(shortcut.get('type') or 'F8'):
        return False
    return (
        bool(getattr(event, 'ctrl', False)) == bool(shortcut.get('ctrl'))
        and bool(getattr(event, 'shift', False)) == bool(shortcut.get('shift'))
        and bool(getattr(event, 'alt', False)) == bool(shortcut.get('alt'))
        and not bool(getattr(event, 'oskey', False))
    )


def _tag_view3d_redraw(context):
    try:
        for area in context.screen.areas:
            if area.type == 'VIEW_3D':
                area.tag_redraw()
    except Exception:
        pass


def _ensure_router_and_toolbar(context):
    try:
        bpy.ops.su_mode.event_router('INVOKE_DEFAULT')
    except Exception as exc:
        print(f"[SU Keymap] event router start skipped: {exc}")
    try:
        from ..core import su_toolbar
        su_toolbar.ensure_handler()
        su_toolbar.tag_redraw(context)
    except Exception:
        pass


def _enable_su_session(context):
    from .create_workspace import switch_to_su_workspace, WORKSPACE_NAME
    from ..mode_manager import set_su_mode_enabled

    wm = context.window_manager
    try:
        current_ws = getattr(context, 'workspace', None)
        if current_ws and getattr(current_ws, 'name', '') != WORKSPACE_NAME:
            wm[_PREVIOUS_WORKSPACE_KEY] = current_ws.name
    except Exception:
        pass

    if not switch_to_su_workspace(context):
        return False, "无法创建或切换 SU Modeling 工作区"

    set_su_mode_enabled(context, True)
    _ensure_router_and_toolbar(context)
    try:
        context.workspace.status_text_set("SU Mode 运行中｜再次按一键快捷键退出")
    except Exception:
        pass
    _tag_view3d_redraw(context)
    return True, "已进入 SU Modeling 工作区并激活 SU 快捷键"


def _disable_su_session(context):
    from .create_workspace import WORKSPACE_NAME
    from ..mode_manager import clear_active_tool, set_su_mode_enabled

    wm = context.window_manager
    set_su_mode_enabled(context, False)
    clear_active_tool(context)
    try:
        context.workspace.status_text_set(None)
    except Exception:
        pass

    prefs = _get_prefs(context)
    restore = True if prefs is None else bool(getattr(prefs, 'toggle_shortcut_restore_workspace', True))
    if restore:
        try:
            prev_name = str(wm.get(_PREVIOUS_WORKSPACE_KEY, '') or '')
            if prev_name and prev_name != WORKSPACE_NAME:
                prev = bpy.data.workspaces.get(prev_name)
                if prev is not None:
                    context.window.workspace = prev
        except Exception as exc:
            print(f"[SU Keymap] restore previous workspace skipped: {exc}")

    try:
        from ..core import su_toolbar
        su_toolbar.tag_redraw(context)
    except Exception:
        pass
    _tag_view3d_redraw(context)
    return True, "已退出 SU Mode"


class SU_OT_toggle_workspace_mode(bpy.types.Operator if bpy else object):
    bl_idname = "su_mode.toggle_workspace_mode"
    bl_label = "一键进入/退出 SU Modeling"
    bl_description = "创建/进入 SU Modeling 工作区并激活 SU 快捷键；再次执行则退出 SU Mode"
    bl_options = {'REGISTER'} if bpy else set()

    def execute(self, context):
        try:
            from ..mode_manager import is_su_mode_enabled
            enabled = is_su_mode_enabled(context)
        except Exception:
            enabled = bool(context.window_manager.get("su_modeling_mode_enabled", False))

        if enabled:
            ok, msg = _disable_su_session(context)
        else:
            ok, msg = _enable_su_session(context)

        if ok:
            self.report({'INFO'}, msg)
            return {'FINISHED'}
        self.report({'ERROR'}, msg)
        return {'CANCELLED'}


class SU_OT_refresh_toggle_shortcut_keymap(bpy.types.Operator if bpy else object):
    bl_idname = "su_mode.refresh_toggle_shortcut_keymap"
    bl_label = "应用一键切换快捷键"
    bl_description = "重新注册 SU Modeling 一键进入/退出快捷键"
    bl_options = {'REGISTER'} if bpy else set()

    def execute(self, context):
        refresh_keymaps()
        shortcut = _shortcut_from_preferences(context)
        if shortcut.get('enabled'):
            mods = []
            if shortcut.get('ctrl'):
                mods.append('Ctrl')
            if shortcut.get('shift'):
                mods.append('Shift')
            if shortcut.get('alt'):
                mods.append('Alt')
            label = '+'.join(mods + [shortcut.get('type', 'F8')])
            self.report({'INFO'}, f"SU 一键切换快捷键已应用：{label}")
        else:
            self.report({'INFO'}, "SU 一键切换快捷键已关闭")
        return {'FINISHED'}


_CLASSES = (SU_OT_toggle_workspace_mode, SU_OT_refresh_toggle_shortcut_keymap) if bpy else ()


def unregister_keymaps():
    if bpy is None:
        addon_keymaps.clear()
        return True
    try:
        wm = bpy.context.window_manager if getattr(bpy, "context", None) else None
        kc = wm.keyconfigs.addon if wm and wm.keyconfigs else None
        if kc:
            for km, kmi in list(addon_keymaps):
                try:
                    km.keymap_items.remove(kmi)
                except Exception:
                    pass
    finally:
        addon_keymaps.clear()
    return True


def register_keymaps():
    if bpy is None:
        return True
    unregister_keymaps()
    shortcut = _shortcut_from_preferences(bpy.context)
    if not shortcut.get('enabled', True):
        return True

    wm = bpy.context.window_manager if getattr(bpy, "context", None) else None
    kc = wm.keyconfigs.addon if wm and wm.keyconfigs else None
    if kc is None:
        return False

    key_type = shortcut.get('type') or 'F8'
    try:
        km = kc.keymaps.new(name='3D View', space_type='VIEW_3D')
        kmi = km.keymap_items.new(
            SU_OT_toggle_workspace_mode.bl_idname,
            key_type,
            'PRESS',
            ctrl=bool(shortcut.get('ctrl')),
            shift=bool(shortcut.get('shift')),
            alt=bool(shortcut.get('alt')),
        )
        addon_keymaps.append((km, kmi))
        mods = []
        if shortcut.get('ctrl'):
            mods.append('Ctrl')
        if shortcut.get('shift'):
            mods.append('Shift')
        if shortcut.get('alt'):
            mods.append('Alt')
        print(f"[SU Keymap] registered session toggle: {'+'.join(mods + [key_type])}")
        return True
    except Exception as exc:
        print(f"[SU Keymap] register failed: {exc}")
        return False


def refresh_keymaps():
    return register_keymaps()


def register():
    if bpy is None:
        return
    for cls in _CLASSES:
        try:
            bpy.utils.register_class(cls)
        except ValueError:
            pass
    register_keymaps()


def unregister():
    if bpy is None:
        return
    unregister_keymaps()
    for cls in reversed(_CLASSES):
        try:
            bpy.utils.unregister_class(cls)
        except RuntimeError:
            pass
