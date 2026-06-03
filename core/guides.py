# su_modeling_mode/core/guides.py
# -*- coding: utf-8 -*-
"""SketchUp-style guide/reference line helpers.

v1.4.3 direction:
- Guide display is a lightweight color-customizable Curve line, not a thick Mesh bar.
- Guide objects still carry logical start/end data and remain selectable/movable.
- Snapping is guide-aware and bidirectional through snap_engine._guide_candidates():
  objects can snap to guides, and selected guide objects can be moved/snapped to geometry.
- Dashed/mesh visual experiments are intentionally removed from creation path because
  they looked like real geometry or were unreliable in some viewports.
"""

from mathutils import Vector, Matrix

try:
    import bpy
except Exception:  # pragma: no cover - tests can import outside Blender
    bpy = None

GUIDE_COLLECTION_NAME = "_SU_Guides"
GUIDE_PROP = "su_guide"
GUIDE_TYPE_PROP = "su_guide_type"
GUIDE_START_PROP = "su_guide_start"  # stored in object-local coordinates
GUIDE_END_PROP = "su_guide_end"      # stored in object-local coordinates
GUIDE_VISIBLE_WM_KEY = "su_guides_visible"

GUIDE_MATERIAL_NAME = "_SU_Guide_Grey_Line_Material"
GUIDE_MATERIAL_COLOR = (0.55, 0.55, 0.55, 1.0)
GUIDE_COLOR_WM_PROP = "su_guide_color"
GUIDE_CREATE_ON_CONFIRM_PROP = "su_guide_create_on_confirm"
# A very small bevel keeps the curve visible in solid/material views while still
# feeling like a guide line rather than a modeled bar.  The object is hidden from
# render and snap_engine skips guide display geometry, so it will not pollute the
# model or snapping with tube vertices.
GUIDE_CURVE_BEVEL_DEPTH = 0.0
GUIDE_CURVE_RESOLUTION = 1

# Backwards compatibility names used by older docs/operators.
GUIDE_VIEWPORT_BEVEL_DEPTH = GUIDE_CURVE_BEVEL_DEPTH
GUIDE_MESH_THICKNESS = GUIDE_CURVE_BEVEL_DEPTH
GUIDE_DASH_MAX_SEGMENTS = 0
GUIDE_DASH_RATIO = 1.0

# Global viewport overlay: the actual Curve object stays lightweight/selectable,
# while the colored guide display is drawn explicitly.  This avoids Blender
# solid/wire viewport modes showing completed guide curves as black even when
# their material/object color was updated.
_GUIDE_DRAW_HANDLE = None


def _as_tuple3(v):
    v = Vector(v)
    return (float(v.x), float(v.y), float(v.z))


def _guide_collection(context):
    if bpy is None:
        return None
    scene = getattr(context, "scene", None) or bpy.context.scene
    col = bpy.data.collections.get(GUIDE_COLLECTION_NAME)
    if col is None:
        col = bpy.data.collections.new(GUIDE_COLLECTION_NAME)
    try:
        if col.name not in {child.name for child in scene.collection.children}:
            scene.collection.children.link(col)
    except Exception:
        try:
            scene.collection.children.link(col)
        except Exception:
            pass
    return col


def _ensure_collection_visible_in_view_layer(context, col):
    if context is None or col is None:
        return
    try:
        root = context.view_layer.layer_collection
    except Exception:
        return

    def walk(layer_col):
        try:
            if getattr(layer_col, "collection", None) == col:
                try:
                    layer_col.exclude = False
                except Exception:
                    pass
                try:
                    layer_col.hide_viewport = False
                except Exception:
                    pass
                return True
        except Exception:
            pass
        for child in getattr(layer_col, "children", []) or []:
            if walk(child):
                return True
        return False

    walk(root)


def _request_view3d_redraw(context=None):
    try:
        ctx = context or (bpy.context if bpy is not None else None)
        screen = getattr(ctx, "screen", None)
        for area in getattr(screen, "areas", []) or []:
            if getattr(area, "type", None) == "VIEW_3D":
                area.tag_redraw()
    except Exception:
        pass


def _draw_guides_overlay():
    """Draw completed guide lines with the configured color in every 3D view.

    The selectable guide entity is still a lightweight Curve object.  The overlay
    is only visual feedback, but it makes the completed guide color independent
    from Blender's viewport color mode, which can otherwise show curves as black.
    """
    if bpy is None:
        return
    try:
        context = bpy.context
        if not guides_visible(context):
            return
        color = get_guide_color(context)
        try:
            from .gpu_compat import draw_polyline_2d
        except Exception:
            return
        for obj in iter_guide_objects(context) or []:
            try:
                p0, p1 = guide_line_points(obj)
                if p0 is None or p1 is None:
                    continue
                draw_polyline_2d([p0, p1], indices=[(0, 1)], color=color, line_width=2.0)
            except Exception:
                continue
    except Exception:
        pass


def _ensure_guide_overlay_handler():
    global _GUIDE_DRAW_HANDLE
    if bpy is None or _GUIDE_DRAW_HANDLE is not None:
        return
    try:
        _GUIDE_DRAW_HANDLE = bpy.types.SpaceView3D.draw_handler_add(
            _draw_guides_overlay, (), 'WINDOW', 'POST_VIEW'
        )
    except Exception:
        _GUIDE_DRAW_HANDLE = None


def _has_guide_objects():
    if bpy is None:
        return False
    try:
        col = bpy.data.collections.get(GUIDE_COLLECTION_NAME)
        if col is None:
            return False
        return any(is_guide_object(obj) for obj in list(col.objects))
    except Exception:
        return False


def _remove_guide_overlay_handler():
    global _GUIDE_DRAW_HANDLE
    if bpy is None or _GUIDE_DRAW_HANDLE is None:
        return
    try:
        bpy.types.SpaceView3D.draw_handler_remove(_GUIDE_DRAW_HANDLE, 'WINDOW')
    except Exception:
        pass
    _GUIDE_DRAW_HANDLE = None


def guides_visible(context):
    try:
        return bool(context.window_manager.get(GUIDE_VISIBLE_WM_KEY, True))
    except Exception:
        return True


def set_guides_visible(context, visible):
    if bpy is None:
        return
    try:
        context.window_manager[GUIDE_VISIBLE_WM_KEY] = bool(visible)
    except Exception:
        pass
    col = bpy.data.collections.get(GUIDE_COLLECTION_NAME)
    if col:
        if visible:
            _ensure_collection_visible_in_view_layer(context, col)
            if _has_guide_objects():
                _ensure_guide_overlay_handler()
        else:
            _remove_guide_overlay_handler()
        try:
            col.hide_viewport = not bool(visible)
        except Exception:
            pass
        for obj in col.objects:
            try:
                obj.hide_viewport = not bool(visible)
            except Exception:
                pass
            try:
                obj.hide_set(not bool(visible))
            except Exception:
                pass

    _request_view3d_redraw(context)


def is_guide_object(obj):
    try:
        return bool(obj.get(GUIDE_PROP, False))
    except Exception:
        return False


def get_guide_color(context=None):
    """Return the current user-configured guide color.

    Stored on WindowManager so it is available without requiring add-on
    preferences to be opened.  The default stays SU-like neutral grey.
    """
    if context is not None:
        try:
            wm = context.window_manager
            value = getattr(wm, GUIDE_COLOR_WM_PROP)
            if value is not None and len(value) >= 3:
                alpha = float(value[3]) if len(value) > 3 else 1.0
                return (float(value[0]), float(value[1]), float(value[2]), alpha)
        except Exception:
            try:
                value = context.window_manager.get(GUIDE_COLOR_WM_PROP)
                if value is not None and len(value) >= 3:
                    alpha = float(value[3]) if len(value) > 3 else 1.0
                    return (float(value[0]), float(value[1]), float(value[2]), alpha)
            except Exception:
                pass
    try:
        if bpy is not None and getattr(bpy, "context", None) is not None:
            wm = bpy.context.window_manager
            value = getattr(wm, GUIDE_COLOR_WM_PROP)
            if value is not None and len(value) >= 3:
                alpha = float(value[3]) if len(value) > 3 else 1.0
                return (float(value[0]), float(value[1]), float(value[2]), alpha)
    except Exception:
        try:
            value = bpy.context.window_manager.get(GUIDE_COLOR_WM_PROP)
            if value is not None and len(value) >= 3:
                alpha = float(value[3]) if len(value) > 3 else 1.0
                return (float(value[0]), float(value[1]), float(value[2]), alpha)
        except Exception:
            pass
    return GUIDE_MATERIAL_COLOR


def _guide_material(context=None):
    if bpy is None:
        return None
    mat = bpy.data.materials.get(GUIDE_MATERIAL_NAME)
    if mat is None:
        mat = bpy.data.materials.new(GUIDE_MATERIAL_NAME)
    color = get_guide_color(context)
    try:
        mat.diffuse_color = color
    except Exception:
        pass

    # Make the color visible in more viewport modes.  A plain diffuse_color can
    # be ignored by some Blender solid/wire settings; setting the node color too
    # makes the guide color customization much more reliable.
    try:
        mat.use_nodes = True
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
        if bsdf is not None:
            for input_name in ("Base Color", "Alpha"):
                try:
                    if input_name == "Base Color":
                        bsdf.inputs[input_name].default_value = color
                    else:
                        bsdf.inputs[input_name].default_value = float(color[3])
                except Exception:
                    pass
    except Exception:
        try:
            mat.use_nodes = False
        except Exception:
            pass
    try:
        mat.blend_method = 'BLEND'
    except Exception:
        pass
    return mat


def _build_curve_data(name, start, end, context=None):
    curve = bpy.data.curves.new(name, type='CURVE')
    curve.dimensions = '3D'
    curve.resolution_u = GUIDE_CURVE_RESOLUTION
    curve.bevel_depth = GUIDE_CURVE_BEVEL_DEPTH
    curve.bevel_resolution = 0
    try:
        curve.twist_smooth = 0
    except Exception:
        pass
    spline = curve.splines.new('POLY')
    spline.points.add(1)
    s = Vector(start)
    e = Vector(end)
    spline.points[0].co = (float(s.x), float(s.y), float(s.z), 1.0)
    spline.points[1].co = (float(e.x), float(e.y), float(e.z), 1.0)
    mat = _guide_material(context)
    if mat is not None:
        curve.materials.append(mat)
    return curve


def _curve_endpoints_fallback(obj):
    try:
        pts = []
        data = getattr(obj, "data", None)
        for sp in getattr(data, "splines", []):
            for p in sp.points:
                pts.append(Vector((p.co.x, p.co.y, p.co.z)))
        if len(pts) >= 2:
            return pts[0], pts[-1]
    except Exception:
        pass
    return None, None


def _mesh_endpoints_fallback(obj):
    try:
        data = getattr(obj, "data", None)
        pts = [Vector(v.co) for v in getattr(data, "vertices", [])]
        if len(pts) < 2:
            return None, None
        best = (pts[0], pts[1], -1.0)
        for i, a in enumerate(pts):
            for b in pts[i + 1:]:
                d = (b - a).length_squared
                if d > best[2]:
                    best = (a, b, d)
        return best[0], best[1]
    except Exception:
        return None, None


def _apply_visible_guide_style(obj, context=None):
    if obj is None:
        return
    try:
        mat = _guide_material(context)
        data = getattr(obj, "data", None)
        if mat is not None and data is not None and hasattr(data, "materials"):
            if len(data.materials) == 0:
                data.materials.append(mat)
            else:
                data.materials[0] = mat
            try:
                obj.active_material = mat
            except Exception:
                pass
    except Exception:
        pass
    try:
        obj.color = get_guide_color(context)
        obj.show_in_front = True
        obj.hide_render = True
        obj.hide_select = False
        # Use textured/solid viewport display so the material/object color is
        # respected.  Earlier WIRE display kept guides lightweight but could
        # ignore custom colors in Blender's solid view.
        obj.display_type = 'WIRE'
        try:
            obj.visible_camera = False
            obj.visible_diffuse = False
            obj.visible_glossy = False
            obj.visible_shadow = False
        except Exception:
            pass
        try:
            obj.hide_set(False)
        except Exception:
            pass
    except Exception:
        pass
    if context is not None:
        try:
            obj.hide_viewport = not guides_visible(context)
        except Exception:
            pass


def _extract_local_endpoints(obj):
    start = None
    end = None
    try:
        start = obj.get(GUIDE_START_PROP)
        end = obj.get(GUIDE_END_PROP)
    except Exception:
        pass
    if start is not None and end is not None:
        return Vector(start), Vector(end)
    if getattr(obj, "type", None) == 'CURVE':
        return _curve_endpoints_fallback(obj)
    if getattr(obj, "type", None) == 'MESH':
        return _mesh_endpoints_fallback(obj)
    return None, None


def rebuild_guide_curve_visual(obj):
    return rebuild_guide_visual(obj)


def rebuild_guide_visual(obj):
    """Convert/refresh a guide to the lightweight grey Curve-line display."""
    if bpy is None or obj is None or not is_guide_object(obj):
        return False
    start, end = _extract_local_endpoints(obj)
    if start is None or end is None or (Vector(end) - Vector(start)).length <= 1e-9:
        return False
    start = Vector(start)
    end = Vector(end)
    obj[GUIDE_START_PROP] = _as_tuple3(start)
    obj[GUIDE_END_PROP] = _as_tuple3(end)

    if getattr(obj, "type", None) == 'CURVE':
        old_data = getattr(obj, "data", None)
        curve = _build_curve_data(f"{obj.name} Curve", start, end)
        try:
            obj.data = curve
            if old_data is not None:
                try:
                    bpy.data.curves.remove(old_data, do_unlink=True)
                except Exception:
                    pass
            _apply_visible_guide_style(obj)
            return True
        except Exception:
            try:
                bpy.data.curves.remove(curve, do_unlink=True)
            except Exception:
                pass
            return False

    # For older mesh-bar guide objects, create a curve replacement in the same collections.
    name = obj.name
    mw = obj.matrix_world.copy()
    collections = list(getattr(obj, "users_collection", []) or [])
    curve = _build_curve_data(f"{name} Curve", start, end)
    new_obj = bpy.data.objects.new(name + " Line", curve)
    new_obj.matrix_world = mw
    new_obj[GUIDE_PROP] = True
    new_obj[GUIDE_TYPE_PROP] = "LINE"
    new_obj[GUIDE_START_PROP] = _as_tuple3(start)
    new_obj[GUIDE_END_PROP] = _as_tuple3(end)
    _apply_visible_guide_style(new_obj)
    if not collections:
        col = bpy.data.collections.get(GUIDE_COLLECTION_NAME)
        if col is not None:
            collections = [col]
    for col in collections:
        try:
            col.objects.link(new_obj)
        except Exception:
            pass
    try:
        old_data = obj.data
        bpy.data.objects.remove(obj, do_unlink=True)
        if old_data is not None and getattr(old_data, "users", 0) == 0:
            try:
                if getattr(old_data, "bl_rna", None) and old_data.bl_rna.identifier == "Mesh":
                    bpy.data.meshes.remove(old_data, do_unlink=True)
                else:
                    bpy.data.curves.remove(old_data, do_unlink=True)
            except Exception:
                pass
    except Exception:
        pass
    return True


def refresh_all_guide_visuals(context=None):
    if bpy is None:
        return 0
    col = bpy.data.collections.get(GUIDE_COLLECTION_NAME)
    if col is None:
        return 0
    count = 0
    for obj in list(col.objects):
        if rebuild_guide_visual(obj):
            count += 1
    return count


def create_guide_line(context, start, end, name="SU Guide"):
    """Create a lightweight grey Curve guide line with logical snap endpoints."""
    if bpy is None:
        return None
    start = Vector(start)
    end = Vector(end)
    if (end - start).length <= 1e-9:
        return None
    col = _guide_collection(context)
    if col is None:
        return None
    try:
        context.window_manager[GUIDE_VISIBLE_WM_KEY] = True
    except Exception:
        pass
    try:
        col.hide_viewport = False
        col.hide_select = False
    except Exception:
        pass
    _ensure_collection_visible_in_view_layer(context, col)

    curve = _build_curve_data(f"{name} Curve", start, end, context)
    obj = bpy.data.objects.new(name, curve)
    obj[GUIDE_PROP] = True
    obj[GUIDE_TYPE_PROP] = "LINE"
    obj[GUIDE_START_PROP] = _as_tuple3(start)
    obj[GUIDE_END_PROP] = _as_tuple3(end)
    try:
        obj["su_guide_color"] = tuple(float(x) for x in get_guide_color(context))
    except Exception:
        pass
    obj.show_name = False
    _apply_visible_guide_style(obj, context)
    try:
        col.objects.link(obj)
    except Exception:
        return None
    _ensure_guide_overlay_handler()
    try:
        obj.hide_viewport = False
        obj.hide_set(False)
    except Exception:
        pass
    _request_view3d_redraw(context)
    return obj


def iter_guide_objects(context):
    if bpy is None:
        return
    col = bpy.data.collections.get(GUIDE_COLLECTION_NAME)
    if col is None:
        return
    if not guides_visible(context):
        return
    for obj in list(col.objects):
        if is_guide_object(obj):
            yield obj


def guide_line_points(obj):
    """Return current visible world-space guide endpoints."""
    if obj is None:
        return None, None
    try:
        start_local = obj.get(GUIDE_START_PROP)
        end_local = obj.get(GUIDE_END_PROP)
        if start_local is not None and end_local is not None:
            mw = getattr(obj, "matrix_world", Matrix.Identity(4))
            return mw @ Vector(start_local), mw @ Vector(end_local)
    except Exception:
        pass

    start, end = _extract_local_endpoints(obj)
    if start is not None and end is not None:
        try:
            mw = getattr(obj, "matrix_world", Matrix.Identity(4))
            return mw @ Vector(start), mw @ Vector(end)
        except Exception:
            return Vector(start), Vector(end)
    return None, None



def apply_guide_color_to_scene(context=None):
    """Apply current guide color to material and all existing guide objects."""
    if bpy is None:
        return 0
    mat = _guide_material(context)
    count = 0
    col = bpy.data.collections.get(GUIDE_COLLECTION_NAME)
    if col is None:
        return 0
    for obj in list(col.objects):
        if not is_guide_object(obj):
            continue
        try:
            _apply_visible_guide_style(obj, context)
            color = get_guide_color(context)
            try:
                obj["su_guide_color"] = tuple(float(x) for x in color)
            except Exception:
                pass
            data = getattr(obj, "data", None)
            if data is not None:
                try:
                    data.bevel_depth = GUIDE_CURVE_BEVEL_DEPTH
                    data.resolution_u = GUIDE_CURVE_RESOLUTION
                except Exception:
                    pass
            if mat is not None and data is not None and hasattr(data, "materials"):
                if len(data.materials) == 0:
                    data.materials.append(mat)
                else:
                    data.materials[0] = mat
                try:
                    obj.active_material = mat
                except Exception:
                    pass
            count += 1
        except Exception:
            pass
    _request_view3d_redraw(context)
    return count


def _guide_color_update(self, context):
    try:
        apply_guide_color_to_scene(context)
    except Exception:
        pass

def clear_guides(context):
    if bpy is None:
        return 0
    col = bpy.data.collections.get(GUIDE_COLLECTION_NAME)
    if col is None:
        return 0
    count = 0
    for obj in list(col.objects):
        if is_guide_object(obj):
            data = getattr(obj, "data", None)
            try:
                bpy.data.objects.remove(obj, do_unlink=True)
            except Exception:
                pass
            if data:
                try:
                    if getattr(data, "bl_rna", None) and data.bl_rna.identifier == "Mesh":
                        bpy.data.meshes.remove(data, do_unlink=True)
                    else:
                        bpy.data.curves.remove(data, do_unlink=True)
                except Exception:
                    pass
            count += 1
    return count


if bpy:
    class SU_OT_clear_guides(bpy.types.Operator):
        bl_idname = "su_mode.clear_guides"
        bl_label = "清除所有参考线"
        bl_description = "删除 SU 参考线/辅助线，不影响模型几何"
        bl_options = {'REGISTER', 'UNDO'}

        def execute(self, context):
            count = clear_guides(context)
            self.report({'INFO'}, f"已清除 {count} 条 SU 参考线")
            return {'FINISHED'}


    class SU_OT_toggle_guides(bpy.types.Operator):
        bl_idname = "su_mode.toggle_guides"
        bl_label = "显示/隐藏参考线"
        bl_description = "切换 SU 参考线显示状态"
        bl_options = {'REGISTER'}

        def execute(self, context):
            visible = not guides_visible(context)
            set_guides_visible(context, visible)
            self.report({'INFO'}, "SU 参考线已显示" if visible else "SU 参考线已隐藏")
            return {'FINISHED'}


    class SU_OT_refresh_guide_visuals(bpy.types.Operator):
        bl_idname = "su_mode.refresh_guide_visuals"
        bl_label = "刷新参考线显示"
        bl_description = "把已有 SU 参考线刷新为轻量 Curve 线，并保持双向吸附"
        bl_options = {'REGISTER', 'UNDO'}

        def execute(self, context):
            count = refresh_all_guide_visuals(context)
            apply_guide_color_to_scene(context)
            self.report({'INFO'}, f"已刷新 {count} 条 SU 参考线")
            return {'FINISHED'}


    class SU_OT_apply_guide_color(bpy.types.Operator):
        bl_idname = "su_mode.apply_guide_color"
        bl_label = "应用参考线颜色"
        bl_description = "把当前颜色应用到已有 SU 参考线"
        bl_options = {'REGISTER', 'UNDO'}

        def execute(self, context):
            count = apply_guide_color_to_scene(context)
            self.report({'INFO'}, f"已更新 {count} 条已完成参考线颜色")
            return {'FINISHED'}


    _CLASSES = (SU_OT_clear_guides, SU_OT_toggle_guides, SU_OT_refresh_guide_visuals, SU_OT_apply_guide_color)
else:
    _CLASSES = ()


def register():
    if bpy is None:
        return
    try:
        if not hasattr(bpy.types.WindowManager, GUIDE_COLOR_WM_PROP):
            bpy.types.WindowManager.su_guide_color = bpy.props.FloatVectorProperty(
                name="参考线颜色",
                description="SU 参考线显示颜色",
                subtype='COLOR',
                size=4,
                min=0.0,
                max=1.0,
                default=GUIDE_MATERIAL_COLOR,
                update=_guide_color_update,
            )
        if not hasattr(bpy.types.WindowManager, "su_guide_create_on_confirm"):
            bpy.types.WindowManager.su_guide_create_on_confirm = bpy.props.BoolProperty(
                name="确认时创建参考线",
                description="开启：测量后创建 SU 参考线；关闭：只测量距离，不创建参考线",
                default=True,
            )
    except Exception:
        pass
    for cls in _CLASSES:
        try:
            bpy.utils.register_class(cls)
        except ValueError:
            pass
    try:
        if _has_guide_objects() and guides_visible(bpy.context):
            _ensure_guide_overlay_handler()
    except Exception:
        pass


def unregister():
    if bpy is None:
        return
    _remove_guide_overlay_handler()
    try:
        if hasattr(bpy.types.WindowManager, GUIDE_COLOR_WM_PROP):
            del bpy.types.WindowManager.su_guide_color
    except Exception:
        pass
    try:
        if hasattr(bpy.types.WindowManager, "su_guide_create_on_confirm"):
            del bpy.types.WindowManager.su_guide_create_on_confirm
    except Exception:
        pass
    for cls in reversed(_CLASSES):
        try:
            bpy.utils.unregister_class(cls)
        except RuntimeError:
            pass
