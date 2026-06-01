# su_modeling_mode/core/interaction_logger.py
# -*- coding: utf-8 -*-
"""
Lightweight interaction logger for SU Modeling Mode.

Purpose:
- record modal events and resulting tool state in JSON Lines format;
- make field testing reproducible without requiring Blender console access;
- keep logging opt-in and cheap.
"""

import json
import os
import time
from datetime import datetime

try:
    import bpy
except Exception:  # allow unit tests outside Blender
    bpy = None

LOG_ENABLED_KEY = "su_interaction_log_enabled"
LOG_PATH_KEY = "su_interaction_log_path"
LOG_COPY_MAX_CHARS = 240000
LOG_COPY_SIDE_FILE = "su_modeling_mode_last_copied_log.txt"


def _default_log_path():
    base = None
    try:
        base = bpy.app.tempdir if bpy is not None else None
    except Exception:
        base = None
    if not base:
        base = os.path.expanduser("~")
    return os.path.join(base, "su_modeling_mode_interaction_log.jsonl")


def get_log_path(context=None):
    wm = getattr(context, "window_manager", None) if context is not None else None
    try:
        path = wm.get(LOG_PATH_KEY, "") if wm else ""
    except Exception:
        path = ""
    if not path:
        path = _default_log_path()
        try:
            if wm:
                wm[LOG_PATH_KEY] = path
        except Exception:
            pass
    return path


def is_enabled(context=None):
    wm = getattr(context, "window_manager", None) if context is not None else None
    try:
        return bool(wm.get(LOG_ENABLED_KEY, False)) if wm else False
    except Exception:
        return False


def set_enabled(context, enabled=True):
    try:
        context.window_manager[LOG_ENABLED_KEY] = bool(enabled)
        context.window_manager[LOG_PATH_KEY] = get_log_path(context)
    except Exception:
        pass
    if enabled:
        log(context, "logger", "enabled", {"path": get_log_path(context)})
    else:
        # write before disabling is not possible if already set false above, so do direct write
        _write_record(get_log_path(context), {
            "ts": datetime.utcnow().isoformat(timespec="milliseconds") + "Z",
            "perf": round(time.perf_counter(), 6),
            "tool": "logger",
            "action": "disabled",
            "data": {"path": get_log_path(context)},
        })


def clear_log(context=None):
    path = get_log_path(context)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write("")
        return True, path
    except Exception as e:
        return False, f"{path} :: {e}"

def read_log_text(context=None, max_chars=LOG_COPY_MAX_CHARS):
    """Read interaction log text for clipboard sharing.

    Returns (ok, text_or_message, path, truncated).  This function is deliberately
    tolerant: even if the log file has not been created yet, it returns a small
    diagnostic payload that can still be copied and sent back for debugging.
    """
    path = get_log_path(context)
    try:
        exists = os.path.exists(path)
        if exists:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                text = f.read()
        else:
            text = ""

        if not text.strip():
            state = "日志文件不存在" if not exists else "日志文件为空"
            text = (
                "【SU Modeling Mode 操作记录诊断】\n"
                f"状态: {state}\n"
                f"日志路径: {path}\n"
                "建议: 先点击“开启记录”，复现一次操作，然后再次点击“复制日志”。\n"
            )

        truncated = False
        try:
            keep = int(max_chars or LOG_COPY_MAX_CHARS)
        except Exception:
            keep = LOG_COPY_MAX_CHARS
        keep = max(10000, keep)
        if len(text) > keep:
            text = (
                "【SU Modeling Mode 日志较长，已自动复制最后 "
                + str(keep)
                + " 个字符；如仍不够，请直接发送日志文件。】\n"
                + "【日志路径】" + path + "\n"
                + text[-keep:]
            )
            truncated = True
        return True, text, path, truncated
    except Exception as e:
        fallback = (
            "【SU Modeling Mode 操作记录读取失败】\n"
            f"日志路径: {path}\n"
            f"错误: {e}\n"
        )
        return True, fallback, path, False


def _copy_text_to_clipboard(context, text):
    """Best-effort clipboard copy with Blender-version fallbacks."""
    errors = []
    targets = []
    try:
        if context is not None and getattr(context, "window_manager", None) is not None:
            targets.append(context.window_manager)
    except Exception as e:
        errors.append(str(e))
    try:
        if bpy is not None and getattr(bpy.context, "window_manager", None) is not None:
            wm = bpy.context.window_manager
            if wm not in targets:
                targets.append(wm)
    except Exception as e:
        errors.append(str(e))

    for wm in targets:
        try:
            wm.clipboard = text
            # Read-back check catches a few platform-specific no-op failures.
            try:
                if getattr(wm, "clipboard", None) == text:
                    return True, ""
            except Exception:
                return True, ""
            return True, ""
        except Exception as e:
            errors.append(str(e))

    return False, "; ".join(errors) if errors else "unknown clipboard error"


def write_log_side_copy(context=None, text=""):
    """Write the would-be clipboard payload to a temp file as a fallback."""
    try:
        base = os.path.dirname(get_log_path(context)) or _default_log_path()
        if os.path.isfile(base):
            base = os.path.dirname(base)
        os.makedirs(base, exist_ok=True)
        path = os.path.join(base, LOG_COPY_SIDE_FILE)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text or "")
        return True, path
    except Exception as e:
        return False, str(e)

def _json_safe(value):
    try:
        # mathutils Vector/Matrix support tuple/list conversion partially.
        if hasattr(value, "to_tuple"):
            return list(value.to_tuple())
        if hasattr(value, "__iter__") and not isinstance(value, (str, bytes, dict, list, tuple)):
            return list(value)
    except Exception:
        pass
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _write_record(path, record):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(_json_safe(record), ensure_ascii=False, sort_keys=True) + "\n")
        return True
    except Exception as e:
        try:
            print(f"[SU InteractionLog] write failed: {e}")
        except Exception:
            pass
        return False


def log(context, tool, action, data=None):
    if not is_enabled(context):
        return False
    record = {
        "ts": datetime.utcnow().isoformat(timespec="milliseconds") + "Z",
        "perf": round(time.perf_counter(), 6),
        "tool": str(tool),
        "action": str(action),
        "data": data or {},
    }
    return _write_record(get_log_path(context), record)


def log_event(tool, action, data=None):
    """Convenience logger for modal tools that do not carry context around."""
    try:
        ctx = bpy.context if bpy is not None else None
    except Exception:
        ctx = None
    return log(ctx, tool, action, data)


def event_payload(event):
    if event is None:
        return {}
    payload = {}
    for name in ("type", "value", "ctrl", "shift", "alt", "oskey", "mouse_region_x", "mouse_region_y"):
        try:
            payload[name] = getattr(event, name)
        except Exception:
            pass
    return payload


class SU_OT_toggle_interaction_log(bpy.types.Operator if bpy else object):
    bl_idname = "su_mode.toggle_interaction_log"
    bl_label = "Toggle SU Interaction Log"
    bl_description = "开启/关闭 SU 操作记录日志，用于调试 Move/吸附/快捷键事件"
    bl_options = {'REGISTER'}

    def execute(self, context):
        new_state = not is_enabled(context)
        set_enabled(context, new_state)
        self.report({'INFO'}, f"SU 操作记录已{'开启' if new_state else '关闭'}: {get_log_path(context)}")
        return {'FINISHED'}


class SU_OT_clear_interaction_log(bpy.types.Operator if bpy else object):
    bl_idname = "su_mode.clear_interaction_log"
    bl_label = "Clear SU Interaction Log"
    bl_description = "清空 SU 操作记录日志"
    bl_options = {'REGISTER'}

    def execute(self, context):
        ok, msg = clear_log(context)
        if ok:
            self.report({'INFO'}, f"SU 操作记录已清空: {msg}")
        else:
            self.report({'WARNING'}, f"清空失败: {msg}")
        return {'FINISHED'}


class SU_OT_copy_interaction_log(bpy.types.Operator if bpy else object):
    bl_idname = "su_mode.copy_interaction_log"
    bl_label = "Copy SU Interaction Log"
    bl_description = "一键复制 SU 操作记录日志内容，方便粘贴发送给开发者"
    bl_options = {'REGISTER'}

    def execute(self, context):
        ok, text, path, truncated = read_log_text(context, max_chars=LOG_COPY_MAX_CHARS)
        # read_log_text is intentionally tolerant and should normally return ok=True.
        if not ok:
            self.report({'WARNING'}, text)
            return {'CANCELLED'}

        copied, err = _copy_text_to_clipboard(context, text)
        suffix = "（日志较长，已复制尾部）" if truncated else ""
        if copied:
            self.report({'INFO'}, f"已复制 SU 操作记录{suffix}: {path}")
            return {'FINISHED'}

        wrote, side_path = write_log_side_copy(context, text)
        if wrote:
            self.report({'WARNING'}, f"剪贴板不可用，已把日志内容写入: {side_path}；剪贴板错误: {err}")
        else:
            self.report({'WARNING'}, f"复制日志失败: {err}；备用写入也失败: {side_path}")
        return {'CANCELLED'}


_CLASSES = () if bpy is None else (
    SU_OT_toggle_interaction_log,
    SU_OT_clear_interaction_log,
    SU_OT_copy_interaction_log,
)


def register():
    if bpy is None:
        return
    for cls in _CLASSES:
        try:
            bpy.utils.register_class(cls)
        except ValueError:
            pass


def unregister():
    if bpy is None:
        return
    for cls in reversed(_CLASSES):
        try:
            bpy.utils.unregister_class(cls)
        except RuntimeError:
            pass
