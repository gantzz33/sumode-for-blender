# -*- coding: utf-8 -*-
"""Basic SU-style viewport preferences for Phase 1/1.1.1."""

try:
    import bpy
except Exception:
    bpy = None

try:
    from ..preferences import (
        apply_unit_settings_to_scene,
        get_addon_preferences,
        get_default_input_unit,
        SCENE_LENGTH_UNITS,
    )
except Exception:
    apply_unit_settings_to_scene = None
    get_addon_preferences = None
    get_default_input_unit = None
    SCENE_LENGTH_UNITS = {'MM': 'MILLIMETERS', 'CM': 'CENTIMETERS', 'M': 'METERS'}


def apply_scene_units(scene, context=None, system="METRIC", length_unit=None, scale_length=1.0):
    if scene is None:
        return False
    try:
        if apply_unit_settings_to_scene is not None and context is not None:
            return apply_unit_settings_to_scene(context)
        unit = get_default_input_unit(context) if get_default_input_unit else 'MM'
        scene.unit_settings.system = system
        scene.unit_settings.length_unit = length_unit or SCENE_LENGTH_UNITS.get(unit, 'MILLIMETERS')
        scene.unit_settings.scale_length = scale_length
        return True
    except Exception as exc:
        print(f"[SU Workspace] apply_scene_units skipped: {exc}")
        return False


def _scene_is_complex_for_wire_overlay(context, mesh_object_limit=80, element_limit=250000):
    scene = getattr(context, "scene", None)
    if scene is None:
        return False
    mesh_count = 0
    element_count = 0
    try:
        for obj in getattr(scene, "objects", []) or []:
            if getattr(obj, "type", None) != 'MESH':
                continue
            mesh_count += 1
            if mesh_count > int(mesh_object_limit):
                return True
            data = getattr(obj, "data", None)
            if data is None:
                continue
            try:
                element_count += len(data.vertices) + len(data.edges) + len(data.polygons)
            except Exception:
                continue
            if element_count > int(element_limit):
                return True
    except Exception:
        return False
    return False


def _apply_wire_overlay(space, prefs=None, context=None):
    try:
        show_wire = getattr(prefs, 'show_su_wire_overlay', False) if prefs else False
        wire_opacity = getattr(prefs, 'wire_opacity', 0.35) if prefs else 0.35
        auto_guard = getattr(prefs, 'auto_disable_wire_overlay_on_complex_scene', True) if prefs else True
        if show_wire and auto_guard and _scene_is_complex_for_wire_overlay(context):
            show_wire = False
            print("[SU Workspace] wire overlay skipped for complex scene")
        space.overlay.show_wireframes = bool(show_wire)
        space.overlay.wireframe_opacity = float(wire_opacity)
    except Exception:
        pass
    try:
        # Keep Blender's default line width; users asked for width 1, which is the default/normal line style.
        space.overlay.show_face_center = False
    except Exception:
        pass


def _apply_floor_axis_overlay(space, prefs=None):
    """Apply SU workspace floor/axis defaults from add-on preferences."""
    try:
        hide_floor = getattr(prefs, 'hide_su_floor_grid_by_default', True) if prefs else True
        space.overlay.show_floor = not bool(hide_floor)
    except Exception:
        pass
    try:
        show_axes = getattr(prefs, 'show_su_xyz_axes', True) if prefs else True
        space.overlay.show_axis_x = bool(show_axes)
        space.overlay.show_axis_y = bool(show_axes)
        if hasattr(space.overlay, 'show_axis_z'):
            space.overlay.show_axis_z = bool(show_axes)
    except Exception:
        pass


def apply_viewport_clip(context, clip_end=100000.0, lens=35.0):
    if context is None or getattr(context, "screen", None) is None:
        return False
    changed = False
    prefs = get_addon_preferences(context) if get_addon_preferences else None
    try:
        for area in context.screen.areas:
            if area.type != 'VIEW_3D':
                continue
            for space in area.spaces:
                if space.type != 'VIEW_3D':
                    continue
                try:
                    space.clip_end = clip_end
                    space.lens = lens
                    _apply_floor_axis_overlay(space, prefs)
                    space.overlay.show_outline_selected = True
                    _apply_wire_overlay(space, prefs, context=context)
                    space.shading.type = 'SOLID'
                    space.shading.light = 'STUDIO'
                    space.shading.show_cavity = bool(getattr(prefs, 'show_su_cavity', False)) if prefs else False
                    changed = True
                except Exception as exc:
                    print(f"[SU Workspace] viewport style partial skip: {exc}")
    except Exception as exc:
        print(f"[SU Workspace] apply_viewport_clip skipped: {exc}")
    return changed


def _is_timeline_area(area):
    """Return True for Blender's Timeline editor area."""
    try:
        if area.type == 'DOPESHEET_EDITOR':
            ui_types = [getattr(space, 'ui_type', '') for space in area.spaces]
            return (not ui_types) or ('TIMELINE' in ui_types)
        return area.type in {'NLA_EDITOR', 'GRAPH_EDITOR'}
    except Exception:
        return False


def close_timeline_areas(context):
    """Remove Timeline editors from the SU workspace as reliably as Blender allows.

    Blender 4.x 的 area_close 对上下文非常敏感，某些布局中会静默失败，
    导致用户仍然看到底部时间轴。v1.1.5 改为“双保险”：
    1. 优先尝试关闭 Timeline 区域；
    2. 如果关闭失败或关闭后仍存在，则把该区域转换为 VIEW_3D。

    这样即使不能真正合并区域，也能保证 SU Modeling 工作区里不再显示时间轴。
    """
    if context is None or getattr(context, 'screen', None) is None or bpy is None:
        return False
    prefs = get_addon_preferences(context) if get_addon_preferences else None
    if prefs and not getattr(prefs, 'remove_timeline_in_su_workspace', True):
        return False

    changed = False

    def _convert_area_to_view3d(area):
        nonlocal changed
        try:
            area.type = 'VIEW_3D'
            changed = True
            # Apply the same viewport style to the converted area.
            for space in area.spaces:
                if space.type == 'VIEW_3D':
                    try:
                        space.clip_end = 100000.0
                        space.lens = 35.0
                        prefs_local = get_addon_preferences(context) if get_addon_preferences else None
                        _apply_floor_axis_overlay(space, prefs_local)
                        space.overlay.show_outline_selected = True
                        _apply_wire_overlay(space, prefs_local, context=context)
                        space.shading.type = 'SOLID'
                    except Exception:
                        pass
            return True
        except Exception as exc:
            print(f"[SU Workspace] convert timeline fallback skipped: {exc}")
            return False

    # First pass: try to close Timeline areas.
    for area in list(context.screen.areas):
        if len(context.screen.areas) <= 1:
            break
        if not _is_timeline_area(area):
            continue
        try:
            region = next((r for r in area.regions if r.type == 'WINDOW'), None)
            override = {
                'window': context.window,
                'screen': context.screen,
                'area': area,
            }
            if region is not None:
                override['region'] = region
            with context.temp_override(**override):
                bpy.ops.screen.area_close()
            changed = True
        except Exception as exc:
            print(f"[SU Workspace] close timeline skipped, fallback to VIEW_3D: {exc}")
            _convert_area_to_view3d(area)

    # Second pass: if any Timeline area survived, convert it.
    for area in list(context.screen.areas):
        if _is_timeline_area(area):
            _convert_area_to_view3d(area)

    return changed


def apply_su_viewport_style(context):
    scene_ok = apply_scene_units(getattr(context, "scene", None), context=context)
    close_timeline_areas(context)
    view_ok = apply_viewport_clip(context)
    try:
        if context and context.workspace:
            context.workspace.status_text_set("SU Modeling 工作区已就绪 | Space/L/R/C/A/P/M/F/E")
    except Exception:
        pass
    return scene_ok or view_ok
