# su_modeling_mode/tools/__init__.py
# -*- coding: utf-8 -*-
"""
SU Modeling Mode - production tools package.

Package notes:
- formal tools stay in tools/;
- snap/debug variants have been moved to debug/ and are not registered by default;
- register/unregister order is explicit and stable.
"""

import importlib
import traceback

_TOOL_NAMES = [
    "select_tool",
    "pan_tool",
    "line_tool",
    "rectangle_tool",
    "circle_tool",
    "polygon_tool",
    "arc_tool",
    "pushpull_tool",
    "batch_pushpull_tool",
    "move_tool",
    "guide_tool",
    "tape_measure_tool",
    "flip_tool",
    "rotate_tool",
    "offset_tool",
    "follow_me_tool",
    "text3d_tool",
    "array_tool",
    "eraser_tool",
    "curve_to_mesh_tool",
    "face_fill_tool",
    "origin_tool",
    "mesh_inspect_tool",
    "mesh_clean_tool",
    "auto_repair_tool",
]

_LOADED_MODULES = []


def _import_tool(name):
    full_name = f"{__name__}.{name}"
    try:
        mod = importlib.import_module(full_name)
        mod = importlib.reload(mod)
        print(f"[SU Tools] imported: {full_name}")
        return mod
    except Exception as e:
        print(f"[SU Tools] import failed: {full_name}: {e}")
        traceback.print_exc()
        return None


def register():
    global _LOADED_MODULES
    _LOADED_MODULES = []
    for name in _TOOL_NAMES:
        mod = _import_tool(name)
        if mod is None:
            continue
        if not hasattr(mod, "register"):
            _LOADED_MODULES.append(mod)
            continue
        try:
            mod.register()
            print(f"[SU Tools] registered: {mod.__name__}")
            _LOADED_MODULES.append(mod)
        except ValueError:
            print(f"[SU Tools] already registered: {mod.__name__}")
            _LOADED_MODULES.append(mod)
        except Exception as e:
            print(f"[SU Tools] register failed: {mod.__name__}: {e}")
            traceback.print_exc()


def unregister():
    for mod in reversed(_LOADED_MODULES):
        if not hasattr(mod, "unregister"):
            continue
        try:
            mod.unregister()
            print(f"[SU Tools] unregistered: {mod.__name__}")
        except RuntimeError:
            pass
        except Exception as e:
            print(f"[SU Tools] unregister failed: {mod.__name__}: {e}")
            traceback.print_exc()
    _LOADED_MODULES.clear()
