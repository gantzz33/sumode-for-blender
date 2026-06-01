# su_modeling_mode/__init__.py
# -*- coding: utf-8 -*-

bl_info = {
    "name": "SU Modeling Mode",
    "author": "OpenAI / SU Modeling Mode Dev",
    "version": (1, 5, 27),
    "blender": (3, 6, 0),
    "location": "View3D > Sidebar > SU Mode",
    "description": "SketchUp style modeling workspace and tools",
    "category": "3D View",
}

import importlib
import sys
import traceback

_MODULE_NAMES = [
    "localization",
    "preferences",
    "core.fsm",
    "core.event_router",
    "core.gpu_compat",
    "core.overlay_renderer",
    "core.hud",
    "core.su_toolbar",
    "core.plane",
    "core.numeric_input",
    "core.mesh_ops",
    "core.mesh_ops_pushpull_safe",
    "core.pushpull.validators",
    "core.pushpull.loops",
    "core.pushpull.face_context",
    "core.pushpull.classify",
    "core.pushpull.execute",
    "core.pushpull_intent",
    "core.pushpull_kernel",
    "core.pushpull_ops",
    "core.topology_split",
    "core.snap_engine",
    "core.array_copy",
    "core.guides",
    "core.interaction_logger",
    "ops.transaction",
    "workspace",
    "workspace.create_workspace",
    "workspace.su_keymap",
    "workspace.su_viewport_style",
    "tools",
    "mode_manager",
]

_LOADED_MODULES = {}


def _module_full_name(short_name):
    return f"{__name__}.{short_name}"


def _import_or_reload(short_name):
    full_name = _module_full_name(short_name)
    try:
        if full_name in sys.modules:
            mod = importlib.reload(sys.modules[full_name])
            print(f"[SU Addon] reloaded: {full_name}")
        else:
            mod = importlib.import_module(full_name)
            print(f"[SU Addon] imported: {full_name}")
        _LOADED_MODULES[short_name] = mod
        return mod
    except Exception as e:
        print(f"[SU Addon] failed to import/reload {full_name}: {e}")
        traceback.print_exc()
        return None


def _register_module(short_name):
    mod = _LOADED_MODULES.get(short_name)
    if mod is None:
        return False
    if not hasattr(mod, "register"):
        return True
    try:
        mod.register()
        print(f"[SU Addon] registered module: {short_name}")
        return True
    except ValueError as e:
        print(f"[SU Addon] module already registered maybe: {short_name}: {e}")
        return True
    except Exception as e:
        print(f"[SU Addon] register failed: {short_name}: {e}")
        traceback.print_exc()
        return False


def _unregister_module(short_name):
    mod = _LOADED_MODULES.get(short_name)
    if mod is None:
        mod = sys.modules.get(_module_full_name(short_name))
    if mod is None or not hasattr(mod, "unregister"):
        return True
    try:
        mod.unregister()
        print(f"[SU Addon] unregistered module: {short_name}")
        return True
    except RuntimeError:
        return True
    except Exception as e:
        print(f"[SU Addon] unregister failed: {short_name}: {e}")
        traceback.print_exc()
        return False


def register():
    print("=" * 60)
    print("[SU Addon] register begin")
    for short_name in _MODULE_NAMES:
        _import_or_reload(short_name)

    # Registration order: core router -> workspace operators/keymap boundary -> tools -> UI.
    _register_module("preferences")
    _register_module("core.event_router")
    _register_module("core.guides")
    _register_module("core.interaction_logger")
    _register_module("core.su_toolbar")
    _register_module("workspace")
    _register_module("tools")
    _register_module("mode_manager")
    print("[SU Addon] register done")
    print("=" * 60)


def unregister():
    print("=" * 60)
    print("[SU Addon] unregister begin")
    # Reverse order to avoid dangling UI/keymap/tool references.
    _unregister_module("mode_manager")
    _unregister_module("tools")
    _unregister_module("workspace")
    _unregister_module("core.su_toolbar")
    _unregister_module("core.interaction_logger")
    _unregister_module("core.guides")
    _unregister_module("core.event_router")
    _unregister_module("preferences")
    print("[SU Addon] unregister done")
    print("=" * 60)


if __name__ == "__main__":
    register()
