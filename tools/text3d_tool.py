# -*- coding: utf-8 -*-
"""Enhanced SU 3D Text placement and editing operators."""

import os
import bpy
from mathutils import Vector
from bpy_extras.view3d_utils import region_2d_to_origin_3d, region_2d_to_vector_3d

from ..core.overlay_renderer import GhostRenderer
from ..core.text3d_ops import (
    DEFAULT_BEVEL_DEPTH,
    DEFAULT_BODY,
    DEFAULT_CHAR_SPACING,
    DEFAULT_EXTRUDE,
    DEFAULT_LINE_SPACING,
    DEFAULT_SIZE,
    create_or_update_text3d,
    find_text3d_parent,
    non_newline_count,
    parse_character_scales,
    serialize_character_scales,
    set_selected_character_scale,
    update_selected_text3d,
)

try:
    from ..preferences import parse_length_value, format_length_value, get_default_input_unit_label
except Exception:
    parse_length_value = None
    format_length_value = None

    def get_default_input_unit_label(context=None):
        return "mm"


ALIGN_ITEMS = (
    ('LEFT', 'Left', ''),
    ('CENTER', 'Center', ''),
    ('RIGHT', 'Right', ''),
)

LENGTH_CONTROL_SPECS = (
    ("base_size", "base_size_text", "base_size_value", DEFAULT_SIZE),
    ("char_spacing", "char_spacing_text", "char_spacing_value", DEFAULT_CHAR_SPACING),
    ("extrude", "extrude_text", "extrude_value", DEFAULT_EXTRUDE),
    ("bevel_depth", "bevel_depth_text", "bevel_depth_value", DEFAULT_BEVEL_DEPTH),
    ("box_width", "box_width_text", "box_width_value", 0.0),
    ("box_height", "box_height_text", "box_height_value", 0.0),
)


def _redraw(context):
    try:
        for area in context.screen.areas:
            if area.type == 'VIEW_3D':
                area.tag_redraw()
    except Exception:
        pass


def _format_len(value, context, precision=1):
    if format_length_value is not None:
        return format_length_value(float(value or 0.0), context, precision=precision)
    return f"{float(value or 0.0):.3f}m"


def _parse_len(text, context, fallback):
    if parse_length_value is not None:
        parsed = parse_length_value(text, context=context)
        if parsed is not None:
            return max(0.0, parsed)
    try:
        return max(0.0, float(text))
    except Exception:
        return max(0.0, float(fallback or 0.0))


def _event_xy(event):
    return int(getattr(event, "mouse_region_x", 0)), int(getattr(event, "mouse_region_y", 0))


def _op_prop(op, name, default):
    try:
        return getattr(op, name)
    except Exception:
        return default


def _clean_font_path(value):
    text = str(value or "").strip().strip('"')
    if text == "__DEFAULT__":
        return ""
    return text


def _font_label(value):
    path = _clean_font_path(value)
    return os.path.basename(path) if path else "Blender Default"


def _active_text3d_char(context):
    active = getattr(getattr(context, "view_layer", None), "objects", None)
    active_obj = getattr(active, "active", None)
    try:
        if active_obj is not None and bool(active_obj.get("su_text3d_char", False)):
            return active_obj
    except Exception:
        pass
    return None


def _text3d_char_index(obj):
    try:
        return int(obj.get("su_text3d_char_index", -1))
    except Exception:
        return -1


def _text3d_char_scale(obj):
    try:
        return float(obj.get("su_text3d_char_scale", 1.0))
    except Exception:
        return 1.0


def _select_text3d_char(context, parent, char_index):
    if parent is None or char_index is None or int(char_index) < 0:
        return False
    try:
        for child in getattr(parent, "children", []) or []:
            try:
                if bool(child.get("su_text3d_char", False)) and int(child.get("su_text3d_char_index", -1)) == int(char_index):
                    bpy.ops.object.select_all(action='DESELECT')
                    child.select_set(True)
                    context.view_layer.objects.active = child
                    return True
            except Exception:
                continue
    except Exception:
        pass
    return False


class SUText3DTool(bpy.types.Operator):
    bl_idname = "su_mode.text3d_tool"
    bl_label = "SU 3D Text Tool"
    bl_description = "Place enhanced 3D text: click for title text or drag a text box"
    bl_options = {'REGISTER', 'UNDO'}

    _draw_handler = None

    def invoke(self, context, event):
        if find_text3d_parent(context) is not None:
            context.window_manager["su_active_tool"] = "text3d"
            try:
                bpy.ops.su_mode.text3d_edit('INVOKE_DEFAULT')
                return {'FINISHED'}
            except Exception as exc:
                self.report({'ERROR'}, f"打开3D文字编辑失败: {exc}")
                return {'CANCELLED'}

        self.renderer = GhostRenderer()
        self.stage = 0
        self.start_point = None
        self.current_point = None
        self.start_mouse = _event_xy(event)
        self.mouse_x, self.mouse_y = self.start_mouse
        self._draw_handler = bpy.types.SpaceView3D.draw_handler_add(self._draw_overlay, (context,), 'WINDOW', 'POST_VIEW')
        context.window_manager["su_active_tool"] = "text3d"
        context.workspace.status_text_set("3D文字：点击放置标题文字，或拖拽一个文本框")
        context.window_manager.modal_handler_add(self)
        _redraw(context)
        return {'RUNNING_MODAL'}

    def _cleanup(self, context):
        if self._draw_handler is not None:
            try:
                bpy.types.SpaceView3D.draw_handler_remove(self._draw_handler, 'WINDOW')
            except Exception:
                pass
            self._draw_handler = None
        try:
            context.workspace.status_text_set(None)
        except Exception:
            pass
        _redraw(context)

    def _ray_to_world_xy(self, context, event):
        mouse = (event.mouse_region_x, event.mouse_region_y)
        ro = region_2d_to_origin_3d(context.region, context.region_data, mouse)
        rd = region_2d_to_vector_3d(context.region, context.region_data, mouse).normalized()
        if abs(rd.z) < 1e-9:
            return ro + rd * 10.0
        return ro + rd * (-ro.z / rd.z)

    def _is_drag_box(self):
        if self.start_point is None or self.current_point is None:
            return False
        sx, sy = self.start_mouse
        px = abs(int(self.mouse_x) - sx)
        py = abs(int(self.mouse_y) - sy)
        world_delta = self.current_point - self.start_point
        return (px + py) >= 12 and (abs(world_delta.x) > 0.01 or abs(world_delta.y) > 0.01)

    def _box_from_points(self):
        a = Vector(self.start_point)
        b = Vector(self.current_point)
        left = min(a.x, b.x)
        right = max(a.x, b.x)
        top = max(a.y, b.y)
        bottom = min(a.y, b.y)
        loc = Vector((left, top, a.z))
        return loc, max(0.0, right - left), max(0.0, top - bottom)

    def _create_and_edit(self, context):
        if self._is_drag_box():
            loc, width, height = self._box_from_points()
            body = "SU Text\\nText box"
        else:
            loc = Vector(self.start_point or self.current_point or (0, 0, 0))
            width = 0.0
            height = 0.0
            body = DEFAULT_BODY

        ok, obj, msg = create_or_update_text3d(
            context,
            location=loc,
            body=body,
            base_size=DEFAULT_SIZE,
            char_spacing=DEFAULT_CHAR_SPACING,
            line_spacing=DEFAULT_LINE_SPACING,
            extrude=DEFAULT_EXTRUDE,
            bevel_depth=DEFAULT_BEVEL_DEPTH,
            box_width=width,
            box_height=height,
        )
        if not ok:
            self.report({'ERROR'}, msg)
            return False
        _redraw(context)
        try:
            bpy.ops.su_mode.text3d_edit('INVOKE_DEFAULT')
        except Exception as exc:
            self.report({'WARNING'}, f"3D文字已创建，但编辑窗口打开失败: {exc}")
        return True

    def modal(self, context, event):
        if event.type in {'ESC', 'RIGHTMOUSE'} and event.value == 'PRESS':
            self._cleanup(context)
            return {'CANCELLED'}

        if event.type == 'MOUSEMOVE':
            self.mouse_x, self.mouse_y = _event_xy(event)
            if self.stage == 1:
                self.current_point = self._ray_to_world_xy(context, event)
                _redraw(context)
            return {'RUNNING_MODAL'}

        if event.type == 'LEFTMOUSE' and event.value == 'PRESS':
            self.stage = 1
            self.start_mouse = _event_xy(event)
            self.mouse_x, self.mouse_y = self.start_mouse
            self.start_point = self._ray_to_world_xy(context, event)
            self.current_point = self.start_point.copy()
            _redraw(context)
            return {'RUNNING_MODAL'}

        if event.type == 'LEFTMOUSE' and event.value in {'RELEASE', 'CLICK'} and self.stage == 1:
            self.current_point = self._ray_to_world_xy(context, event)
            self._cleanup(context)
            return {'FINISHED'} if self._create_and_edit(context) else {'CANCELLED'}

        return {'RUNNING_MODAL'}

    def _draw_overlay(self, context):
        try:
            if self.stage != 1 or self.start_point is None or self.current_point is None:
                return
            if self._is_drag_box():
                loc, width, height = self._box_from_points()
                pts = [
                    loc,
                    loc + Vector((width, 0, 0)),
                    loc + Vector((width, -height, 0)),
                    loc + Vector((0, -height, 0)),
                ]
                self.renderer.draw_2d_lines(pts, color=(0.0, 0.85, 1.0, 1.0), line_width=2.5)
            else:
                p = Vector(self.current_point)
                s = 0.15
                self.renderer.draw_2d_lines([p + Vector((-s, 0, 0)), p + Vector((s, 0, 0))], color=(1.0, 0.85, 0.1, 1.0), line_width=2.0)
                self.renderer.draw_2d_lines([p + Vector((0, -s, 0)), p + Vector((0, s, 0))], color=(1.0, 0.85, 0.1, 1.0), line_width=2.0)
        except Exception:
            pass


class SUText3DEdit(bpy.types.Operator):
    bl_idname = "su_mode.text3d_edit"
    bl_label = "Edit SU 3D Text"
    bl_description = "Edit selected enhanced SU 3D text with live viewport preview"
    bl_options = {'REGISTER', 'UNDO'}

    use_text_block: bpy.props.BoolProperty(name="使用大段文字文本块", default=False)
    source_text_name: bpy.props.StringProperty(name="大段文字", default="")
    body: bpy.props.StringProperty(name="文字", default=DEFAULT_BODY)
    base_size_text: bpy.props.StringProperty(name="基础大小", default="")
    base_size_value: bpy.props.FloatProperty(name="基础大小调节", default=DEFAULT_SIZE, min=0.001, soft_min=0.001, soft_max=10.0, subtype='DISTANCE')
    char_spacing_text: bpy.props.StringProperty(name="字间距", default="")
    char_spacing_value: bpy.props.FloatProperty(name="字间距调节", default=DEFAULT_CHAR_SPACING, min=0.0, soft_min=0.0, soft_max=2.0, subtype='DISTANCE')
    line_spacing: bpy.props.FloatProperty(name="行间距倍率", default=DEFAULT_LINE_SPACING, min=0.001, soft_max=5.0)
    extrude_text: bpy.props.StringProperty(name="厚度", default="")
    extrude_value: bpy.props.FloatProperty(name="厚度调节", default=DEFAULT_EXTRUDE, min=0.0, soft_min=0.0, soft_max=2.0, subtype='DISTANCE')
    bevel_depth_text: bpy.props.StringProperty(name="倒角", default="")
    bevel_depth_value: bpy.props.FloatProperty(name="倒角调节", default=DEFAULT_BEVEL_DEPTH, min=0.0, soft_min=0.0, soft_max=1.0, subtype='DISTANCE')
    box_width_text: bpy.props.StringProperty(name="文本框宽度", default="")
    box_width_value: bpy.props.FloatProperty(name="文本框宽度调节", default=0.0, min=0.0, soft_min=0.0, soft_max=20.0, subtype='DISTANCE')
    box_height_text: bpy.props.StringProperty(name="文本框高度", default="")
    box_height_value: bpy.props.FloatProperty(name="文本框高度调节", default=0.0, min=0.0, soft_min=0.0, soft_max=20.0, subtype='DISTANCE')
    align_x: bpy.props.EnumProperty(name="对齐", items=ALIGN_ITEMS, default='LEFT')
    font_path: bpy.props.StringProperty(name="字体文件", default="", subtype='FILE_PATH')
    character_scales: bpy.props.StringProperty(name="单字大小", default="")
    selected_char_index: bpy.props.IntProperty(name="选中字序号", description="从 1 开始；选中某个字后会自动读取", default=1, min=1)
    selected_char_scale: bpy.props.FloatProperty(name="选中字大小", default=1.0, min=0.05, soft_max=5.0)

    def _set_length_control(self, context, text_attr, value_attr, value):
        value = max(0.0, float(value or 0.0))
        setattr(self, text_attr, _format_len(value, context, precision=1))
        setattr(self, value_attr, value)

    def _snapshot_length_controls(self):
        self._last_length_texts = {}
        self._last_length_values = {}
        for _key, text_attr, value_attr, _fallback in LENGTH_CONTROL_SPECS:
            self._last_length_texts[text_attr] = str(_op_prop(self, text_attr, ""))
            try:
                self._last_length_values[value_attr] = float(_op_prop(self, value_attr, 0.0))
            except Exception:
                self._last_length_values[value_attr] = 0.0

    def _sync_length_controls(self, context):
        last_texts = getattr(self, "_last_length_texts", None)
        last_values = getattr(self, "_last_length_values", None)
        if last_texts is None or last_values is None:
            self._snapshot_length_controls()
            last_texts = self._last_length_texts
            last_values = self._last_length_values

        values = {}
        for key, text_attr, value_attr, fallback in LENGTH_CONTROL_SPECS:
            text_value = str(_op_prop(self, text_attr, ""))
            try:
                slider_value = max(0.0, float(_op_prop(self, value_attr, fallback)))
            except Exception:
                slider_value = max(0.0, float(fallback or 0.0))

            last_text = str(last_texts.get(text_attr, text_value))
            last_value = float(last_values.get(value_attr, slider_value))
            text_changed = text_value != last_text
            slider_changed = abs(slider_value - last_value) > 1e-9

            if text_changed and not slider_changed:
                value = _parse_len(text_value, context, fallback)
                setattr(self, value_attr, value)
            elif slider_changed and not text_changed:
                value = slider_value
                setattr(self, text_attr, _format_len(value, context, precision=1))
            elif text_changed:
                value = _parse_len(text_value, context, slider_value)
                setattr(self, value_attr, value)
            else:
                value = slider_value

            values[key] = max(0.0, float(value or 0.0))

        self._snapshot_length_controls()
        return values

    def _sync_selected_character_from_active(self, context):
        active_char = _active_text3d_char(context)
        if active_char is None:
            return False
        idx = _text3d_char_index(active_char)
        if idx < 0:
            return False
        if idx == getattr(self, "_last_active_char_index", None):
            return False
        self.selected_char_index = idx + 1
        self.selected_char_scale = _text3d_char_scale(active_char)
        self._last_active_char_index = idx
        self._preserve_active_char_selection = True
        return True

    def _remember_active_character(self, context):
        active_char = _active_text3d_char(context)
        if active_char is None:
            self._preserve_active_char_selection = False
            self._last_active_char_index = None
            return
        idx = _text3d_char_index(active_char)
        self._preserve_active_char_selection = idx >= 0
        self._last_active_char_index = idx if idx >= 0 else None

    def _selected_char_zero_based(self):
        try:
            return max(0, int(_op_prop(self, "selected_char_index", 1) or 1) - 1)
        except Exception:
            return 0

    def _load_from_selection(self, context):
        parent = find_text3d_parent(context)
        if parent is None:
            return False
        self.body = str(parent.get("su_text_body", DEFAULT_BODY))
        self._set_length_control(context, "base_size_text", "base_size_value", float(parent.get("su_text_base_size", DEFAULT_SIZE)))
        self._set_length_control(context, "char_spacing_text", "char_spacing_value", float(parent.get("su_text_char_spacing", DEFAULT_CHAR_SPACING)))
        self.line_spacing = float(parent.get("su_text_line_spacing", DEFAULT_LINE_SPACING))
        self._set_length_control(context, "extrude_text", "extrude_value", float(parent.get("su_text_extrude", DEFAULT_EXTRUDE)))
        self._set_length_control(context, "bevel_depth_text", "bevel_depth_value", float(parent.get("su_text_bevel_depth", DEFAULT_BEVEL_DEPTH)))
        self._set_length_control(context, "box_width_text", "box_width_value", float(parent.get("su_text_box_width", 0.0)))
        self._set_length_control(context, "box_height_text", "box_height_value", float(parent.get("su_text_box_height", 0.0)))
        self.align_x = str(parent.get("su_text_align_x", "LEFT"))
        self.character_scales = str(parent.get("su_text_character_scales", ""))
        active = getattr(getattr(context, "view_layer", None), "objects", None)
        active_obj = getattr(active, "active", None)
        try:
            if active_obj is not None and bool(active_obj.get("su_text3d_char", False)):
                self.selected_char_index = int(active_obj.get("su_text3d_char_index", 0)) + 1
                self.selected_char_scale = float(active_obj.get("su_text3d_char_scale", 1.0))
        except Exception:
            pass
        self.font_path = _clean_font_path(parent.get("su_text_font_path", ""))
        self._remember_active_character(context)
        self._snapshot_length_controls()
        return True

    def _body_value(self):
        if _op_prop(self, "use_text_block", False) and _op_prop(self, "source_text_name", ""):
            try:
                text_block = bpy.data.texts.get(_op_prop(self, "source_text_name", ""))
                if text_block is not None:
                    return text_block.as_string()
            except Exception:
                pass
        return _op_prop(self, "body", DEFAULT_BODY)

    def _settings(self, context):
        lengths = self._sync_length_controls(context)
        body = self._body_value()
        scales = parse_character_scales(_op_prop(self, "character_scales", ""), non_newline_count(body))
        idx = self._selected_char_zero_based()
        if 0 <= idx < len(scales):
            scales[idx] = max(0.05, min(20.0, float(_op_prop(self, "selected_char_scale", 1.0) or 1.0)))
        character_scales = serialize_character_scales(scales)
        return {
            "body": body,
            "base_size": max(0.001, lengths["base_size"]),
            "char_spacing": lengths["char_spacing"],
            "line_spacing": float(_op_prop(self, "line_spacing", DEFAULT_LINE_SPACING)),
            "extrude": lengths["extrude"],
            "bevel_depth": lengths["bevel_depth"],
            "box_width": lengths["box_width"],
            "box_height": lengths["box_height"],
            "align_x": _op_prop(self, "align_x", "LEFT"),
            "font_path": _clean_font_path(_op_prop(self, "font_path", "")),
            "character_scales": character_scales,
        }

    def _live_update(self, context):
        self._sync_selected_character_from_active(context)
        selected_idx = self._selected_char_zero_based()
        preserve_char = bool(getattr(self, "_preserve_active_char_selection", False))
        ok, obj, msg = update_selected_text3d(context, **self._settings(context))
        if ok:
            if preserve_char:
                if _select_text3d_char(context, obj, selected_idx):
                    self._last_active_char_index = selected_idx
            _redraw(context)
        return ok

    def draw(self, context):
        layout = self.layout
        unit = get_default_input_unit_label(context)
        layout.label(text=f"长度输入单位跟随插件设置：{unit}")
        layout.prop(self, "use_text_block")
        if _op_prop(self, "use_text_block", False):
            layout.prop_search(self, "source_text_name", bpy.data, "texts", text="文本块")
            layout.label(text="可在 Blender 文本编辑器中编辑大段文字")
        else:
            layout.prop(self, "body")
            layout.label(text="多行文字可输入 \\n；大段文字建议使用文本块")

        layout.prop(self, "font_path")
        layout.label(text="字体预览：选择字体文件后，视口中的文字会实时变成该字体")
        layout.label(text=f"当前字体：{_font_label(_op_prop(self, 'font_path', ''))}")

        row = layout.row(align=True)
        row.prop(self, "base_size_text")
        row.prop(self, "base_size_value", text="", slider=True)
        row.prop(self, "align_x")
        row = layout.row(align=True)
        row.prop(self, "char_spacing_text")
        row.prop(self, "char_spacing_value", text="", slider=True)
        row.prop(self, "line_spacing", slider=True)
        row = layout.row(align=True)
        row.prop(self, "box_width_text")
        row.prop(self, "box_width_value", text="", slider=True)
        row.prop(self, "box_height_text")
        row.prop(self, "box_height_value", text="", slider=True)
        row = layout.row(align=True)
        row.prop(self, "extrude_text")
        row.prop(self, "extrude_value", text="", slider=True)
        row.prop(self, "bevel_depth_text")
        row.prop(self, "bevel_depth_value", text="", slider=True)
        sub = layout.box()
        sub.label(text="单字大小")
        row = sub.row(align=True)
        row.prop(self, "selected_char_index")
        row.prop(self, "selected_char_scale", slider=True)
        sub.label(text="也可直接编辑完整倍率表")
        layout.prop(self, "character_scales")
        try:
            count = non_newline_count(self._body_value())
            normalized = serialize_character_scales(parse_character_scales(_op_prop(self, "character_scales", ""), count))
            layout.label(text=f"字符数: {count}")
            layout.label(text=f"解析大小: {normalized}")
        except Exception:
            pass

    def invoke(self, context, event):
        if not self._load_from_selection(context):
            self.report({'WARNING'}, "请先选择 SU 3D 文字对象或其中一个字符")
            return {'CANCELLED'}
        return context.window_manager.invoke_props_dialog(self, width=520)

    def check(self, context):
        self._live_update(context)
        try:
            body = self._body_value()
            scales = parse_character_scales(_op_prop(self, "character_scales", ""), non_newline_count(body))
            idx = self._selected_char_zero_based()
            if 0 <= idx < len(scales):
                scales[idx] = max(0.05, min(20.0, float(_op_prop(self, "selected_char_scale", 1.0) or 1.0)))
                self.character_scales = serialize_character_scales(scales)
        except Exception:
            pass
        return True

    def execute(self, context):
        ok, obj, msg = update_selected_text3d(context, **self._settings(context))
        if not ok:
            self.report({'ERROR'}, msg)
            return {'CANCELLED'}
        return {'FINISHED'}


class SUText3DSetCharSize(bpy.types.Operator):
    bl_idname = "su_mode.text3d_set_char_size"
    bl_label = "Set SU 3D Text Character Size"
    bl_description = "Set scale for a selected character in enhanced SU 3D text"
    bl_options = {'REGISTER', 'UNDO'}

    char_index: bpy.props.IntProperty(name="字符序号", description="从 1 开始；选中字时会自动读取", default=1, min=1)
    scale: bpy.props.FloatProperty(name="大小倍率", default=1.0, min=0.05, soft_max=5.0)

    def invoke(self, context, event):
        active = getattr(getattr(context, "view_layer", None), "objects", None)
        active_obj = getattr(active, "active", None)
        try:
            if active_obj is not None and bool(active_obj.get("su_text3d_char", False)):
                self.char_index = int(active_obj.get("su_text3d_char_index", 0)) + 1
                self.scale = float(active_obj.get("su_text3d_char_scale", 1.0))
        except Exception:
            pass
        return context.window_manager.invoke_props_dialog(self, width=320)

    def check(self, context):
        set_selected_character_scale(context, char_index=int(self.char_index) - 1, scale=self.scale)
        _redraw(context)
        return True

    def execute(self, context):
        ok, obj, msg = set_selected_character_scale(context, char_index=int(self.char_index) - 1, scale=self.scale)
        if not ok:
            self.report({'ERROR'}, msg)
            return {'CANCELLED'}
        return {'FINISHED'}


_CLASSES = (
    SUText3DTool,
    SUText3DEdit,
    SUText3DSetCharSize,
)


def register():
    for cls in _CLASSES:
        try:
            bpy.utils.register_class(cls)
        except ValueError:
            pass


def unregister():
    for cls in reversed(_CLASSES):
        try:
            bpy.utils.unregister_class(cls)
        except RuntimeError:
            pass
