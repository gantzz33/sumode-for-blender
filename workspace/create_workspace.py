# -*- coding: utf-8 -*-
"""Create/switch the dedicated SU Modeling workspace."""

import traceback

try:
    import bpy
except Exception:
    bpy = None

from .su_viewport_style import apply_su_viewport_style
try:
    from ..preferences import get_addon_preferences
except Exception:
    get_addon_preferences = None

WORKSPACE_NAME = "SU Modeling"


def get_workspace(name=WORKSPACE_NAME):
    if bpy is None:
        return None
    try:
        return bpy.data.workspaces.get(name)
    except Exception:
        return None



def _has_window_context(context):
    """Return True only when bpy.ops.workspace.add can safely run.

    Blender calls add-on register() with a _RestrictContext while enabling an
    add-on.  In that phase context.view_layer/window are intentionally missing,
    so workspace.add raises the console error reported in v1.2.2.  We now
    defer actual workspace creation until a real UI context exists.
    """
    if context is None:
        return False
    return bool(
        getattr(context, "window", None)
        and getattr(context, "screen", None)
        and getattr(context, "view_layer", None)
    )


def _deferred_workspace_restore():
    # v1.2.5: do not call bpy.ops.workspace.add() from startup/timer context.
    # Blender 4.5 can still reject WORKSPACE_OT_add outside a direct UI operator,
    # even when bpy.context has window/screen members.  Workspace creation is now
    # performed only by the explicit "进入 SU Modeling 工作区" operator.
    return None


def create_su_workspace(context, name=WORKSPACE_NAME):
    if bpy is None or context is None:
        return None
    existing = get_workspace(name)
    if existing is not None:
        return existing
    if not _has_window_context(context):
        print("[SU Workspace] create deferred: UI context is not ready")
        return None
    try:
        # Blender 5.x is stricter about operator context.  Use a UI override
        # when available, while keeping the Blender 3.6/4.x path as fallback.
        area = None
        try:
            area = next((a for a in context.screen.areas if a.type == 'VIEW_3D'), None)
            if area is None and context.screen.areas:
                area = context.screen.areas[0]
        except Exception:
            area = None

        if hasattr(context, 'temp_override') and area is not None:
            with context.temp_override(window=context.window, screen=context.screen, area=area):
                bpy.ops.workspace.add()
        else:
            bpy.ops.workspace.add()

        ws = context.workspace
        ws.name = name
        try:
            ws["su_modeling_workspace"] = True
        except Exception:
            pass
        apply_su_viewport_style(context)
        return ws
    except Exception as exc:
        print(f"[SU Workspace] create failed: {exc}")
        traceback.print_exc()
        return None


def switch_to_su_workspace(context, name=WORKSPACE_NAME):
    if bpy is None or context is None:
        return False
    ws = get_workspace(name) or create_su_workspace(context, name)
    if ws is None:
        return False
    try:
        context.window.workspace = ws
    except Exception:
        try:
            context.workspace = ws
        except Exception as exc:
            print(f"[SU Workspace] switch failed: {exc}")
            return False
    apply_su_viewport_style(context)
    return True


def ensure_su_workspace(context=None, switch=False):
    if bpy is None:
        return False
    context = context or bpy.context
    if switch:
        return switch_to_su_workspace(context)
    ws = get_workspace(WORKSPACE_NAME) or create_su_workspace(context, WORKSPACE_NAME)
    return ws is not None


def _startup_restore_workspace(_dummy=None):
    if bpy is None:
        return
    prefs = get_addon_preferences(bpy.context) if get_addon_preferences else None
    if not prefs or not getattr(prefs, 'auto_restore_workspace', True):
        return
    try:
        # v1.2.5 avoids WORKSPACE_OT_add during load_post. Users can create/switch
        # workspace explicitly from the SU panel after UI is ready.
        if get_workspace(WORKSPACE_NAME) and getattr(prefs, 'auto_switch_workspace_on_startup', False):
            switch_to_su_workspace(bpy.context)
    except Exception as exc:
        print(f"[SU Workspace] startup restore skipped: {exc}")


class SU_OT_switch_workspace(bpy.types.Operator if bpy else object):
    bl_idname = "su_mode.switch_workspace"
    bl_label = "进入 SU Modeling 工作区"
    bl_description = "创建或切换到 SketchUp 风格建模工作区"
    bl_options = {'REGISTER'} if bpy else set()

    def execute(self, context):
        ok = switch_to_su_workspace(context)
        if ok:
            self.report({'INFO'}, "已进入 SU Modeling 工作区")
            return {'FINISHED'}
        self.report({'ERROR'}, "无法创建或切换 SU Modeling 工作区")
        return {'CANCELLED'}


class SU_OT_ensure_workspace_persistent(bpy.types.Operator if bpy else object):
    bl_idname = "su_mode.ensure_workspace_persistent"
    bl_label = "启用启动自动恢复 SU 工作区"
    bl_description = "打开启动时自动恢复选项。下次启动 Blender 时，插件会自动确保 SU Modeling 工作区存在"
    bl_options = {'REGISTER'} if bpy else set()

    def execute(self, context):
        prefs = get_addon_preferences(context) if get_addon_preferences else None
        if prefs:
            prefs.auto_restore_workspace = True
        ok = ensure_su_workspace(context, switch=True)
        if ok:
            self.report({'INFO'}, "已启用启动自动恢复 SU Modeling 工作区")
            return {'FINISHED'}
        self.report({'ERROR'}, "无法启用 SU 工作区自动恢复")
        return {'CANCELLED'}


_CLASSES = (SU_OT_switch_workspace, SU_OT_ensure_workspace_persistent) if bpy else ()


def register():
    if bpy is None:
        return
    for cls in _CLASSES:
        try:
            bpy.utils.register_class(cls)
        except ValueError:
            pass
    try:
        if _startup_restore_workspace not in bpy.app.handlers.load_post:
            bpy.app.handlers.load_post.append(_startup_restore_workspace)
    except Exception:
        pass
    # Register-time best effort must be deferred because Blender uses
    # _RestrictContext while enabling add-ons.
    # No automatic workspace.add() during registration/startup; see v1.2.5 note
    # in _deferred_workspace_restore().


def unregister():
    if bpy is None:
        return
    try:
        if _startup_restore_workspace in bpy.app.handlers.load_post:
            bpy.app.handlers.load_post.remove(_startup_restore_workspace)
    except Exception:
        pass
    for cls in reversed(_CLASSES):
        try:
            bpy.utils.unregister_class(cls)
        except RuntimeError:
            pass
