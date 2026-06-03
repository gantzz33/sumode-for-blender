# -*- coding: utf-8 -*-
"""Floating SU toolbar overlay for VIEW_3D.

The toolbar is drawn in POST_PIXEL so it does not depend on Blender workspace
Tools.  Users can move it away from Blender's native left toolbar, decide which
buttons are visible, and customize button order, text and glyph icons.
"""

try:
    import bpy
    import blf
except Exception:  # pragma: no cover - outside Blender
    bpy = None
    blf = None

try:
    from .gpu_compat import draw_filled_triangles, draw_polyline_2d
except Exception:
    draw_filled_triangles = None
    draw_polyline_2d = None

TOOLBAR_WM_PREFIX = "su_toolbar_tool_visible_"
TOOLBAR_LABEL_PREFIX = "su_toolbar_tool_label_"
TOOLBAR_ICON_PREFIX = "su_toolbar_tool_icon_"
TOOLBAR_ORDER_PREFIX = "su_toolbar_tool_order_"

TOOLBAR_ENABLED_PROP = "su_left_toolbar_enabled"
TOOLBAR_SHOW_LABELS_PROP = "su_left_toolbar_show_labels"
TOOLBAR_LARGE_ICONS_PROP = "su_left_toolbar_large_icons"
TOOLBAR_GROUPED_PROP = "su_left_toolbar_grouped"
TOOLBAR_X_PROP = "su_left_toolbar_x"
TOOLBAR_Y_PROP = "su_left_toolbar_y"
TOOLBAR_COLUMNS_PROP = "su_left_toolbar_columns"
TOOLBAR_LOCKED_PROP = "su_left_toolbar_locked"
TOOLBAR_COLLAPSED_PROP = "su_left_toolbar_collapsed"

# key, label, operator, unicode-ish icon, group
_TOOL_DEFS = [
    ("select", "选择", "su_mode.select_tool", "↗", "基础绘制"),
    ("line", "线", "su_mode.line_tool", "╱", "基础绘制"),
    ("rectangle", "矩形", "su_mode.rectangle_tool", "▭", "基础绘制"),
    ("circle", "圆/多边形", "su_mode.circle_tool", "○", "基础绘制"),
    ("arc", "圆弧", "su_mode.arc_tool_panel_button", "⌒", "基础绘制"),
    ("pushpull", "推拉", "su_mode.pushpull_tool", "▣", "编辑变形"),
    ("batch_pushpull", "批量推拉", "su_mode.batch_pushpull_tool", "▥", "编辑变形"),
    ("move", "移动", "su_mode.move_tool", "↔", "编辑变形"),
    ("rotate", "旋转", "su_mode.rotate_tool", "⟳", "编辑变形"),
    ("offset", "偏移", "su_mode.offset_tool", "◎", "编辑变形"),
    ("follow_me", "路径跟随", "su_mode.follow_me_tool", "⇢", "编辑变形"),
    ("flip", "镜像", "su_mode.flip_tool", "⇋", "编辑变形"),
    ("guide", "参考线/测量", "su_mode.guide_tool", "⌖", "辅助测量"),
    ("tape_measure", "卷尺", "su_mode.tape_measure_tool", "📏", "辅助测量"),
    ("eraser", "橡皮擦", "su_mode.eraser_tool", "×", "辅助测量"),
    ("array", "阵列", "su_mode.array_tool", "▦", "辅助测量"),
    ("text3d", "3D文字", "su_mode.text3d_tool", "🆃", "曲线/网格"),
    ("curve_to_mesh", "曲线转网格", "su_mode.curve_to_mesh_tool", "〰", "曲线/网格"),
    ("face_fill", "封面", "su_mode.face_fill_tool", "□", "曲线/网格"),
    ("origin", "质点居中", "su_mode.origin_tool", "◎", "曲线/网格"),
    ("mesh_inspect", "模型检查", "su_mode.mesh_inspect_tool", "?", "诊断修复"),
    ("mesh_clean", "网格清理", "su_mode.mesh_clean_tool", "⌫", "诊断修复"),
    ("auto_repair", "自动修复", "su_mode.auto_repair_tool", "⚙", "诊断修复"),
]

_DEFAULT_VISIBLE = {
    "select", "line", "rectangle", "circle", "arc", "pushpull", "batch_pushpull", "move",
    "rotate", "offset", "follow_me", "flip", "guide", "tape_measure", "eraser", "text3d"
}

_GROUP_ORDER = ["基础绘制", "编辑变形", "辅助测量", "曲线/网格", "诊断修复"]
_DRAW_HANDLE = None
_LAST_BUTTONS = []
_DRAGGING = False
_DRAG_START_MOUSE = (0, 0)
_DRAG_START_X = 72
_DRAG_START_TOP_OFFSET = 78


def visibility_prop(key):
    return TOOLBAR_WM_PREFIX + key


def label_prop(key):
    return TOOLBAR_LABEL_PREFIX + key


def icon_prop(key):
    return TOOLBAR_ICON_PREFIX + key


def order_prop(key):
    return TOOLBAR_ORDER_PREFIX + key


def default_tool_definitions():
    return list(_TOOL_DEFS)


def default_order_for_key(key):
    for idx, item in enumerate(_TOOL_DEFS):
        if item[0] == key:
            return (idx + 1) * 10
    return 9999


def _tool_index(key):
    for idx, item in enumerate(_TOOL_DEFS):
        if item[0] == key:
            return idx
    return 9999


def _tool_default(key):
    for item in _TOOL_DEFS:
        if item[0] == key:
            return item
    return None


def _wm_get_bool(context, prop_name, default=True):
    try:
        wm = context.window_manager
        if hasattr(wm, prop_name):
            return bool(getattr(wm, prop_name))
        return bool(wm.get(prop_name, default))
    except Exception:
        return bool(default)


def _wm_get_int(context, prop_name, default=0):
    try:
        wm = context.window_manager
        if hasattr(wm, prop_name):
            return int(getattr(wm, prop_name))
        return int(wm.get(prop_name, default))
    except Exception:
        return int(default)


def _wm_get_str(context, prop_name, default=""):
    try:
        wm = context.window_manager
        if hasattr(wm, prop_name):
            value = getattr(wm, prop_name)
        else:
            value = wm.get(prop_name, default)
        return str(value or default)
    except Exception:
        return str(default)


def _wm_set(context, prop_name, value):
    try:
        setattr(context.window_manager, prop_name, value)
    except Exception:
        try:
            context.window_manager[prop_name] = value
        except Exception:
            pass


def is_toolbar_enabled(context=None):
    if bpy is None:
        return False
    context = context or bpy.context
    return _wm_get_bool(context, TOOLBAR_ENABLED_PROP, True)


def _show_labels(context):
    return _wm_get_bool(context, TOOLBAR_SHOW_LABELS_PROP, True)


def _large_icons(context):
    return _wm_get_bool(context, TOOLBAR_LARGE_ICONS_PROP, False)


def _grouped(context):
    return _wm_get_bool(context, TOOLBAR_GROUPED_PROP, True)


def _locked(context):
    return _wm_get_bool(context, TOOLBAR_LOCKED_PROP, False)


def _collapsed(context):
    return _wm_get_bool(context, TOOLBAR_COLLAPSED_PROP, False)


def _columns(context):
    return max(1, min(6, _wm_get_int(context, TOOLBAR_COLUMNS_PROP, 1)))


def tool_visible(context, key):
    return _wm_get_bool(context, visibility_prop(key), key in _DEFAULT_VISIBLE)


def _customized_tool_def(context, item):
    key, default_label, op, default_icon, group = item
    label = _wm_get_str(context, label_prop(key), "").strip() or default_label
    icon = _wm_get_str(context, icon_prop(key), "").strip() or default_icon
    return key, label, op, icon, group


def configured_tool_definitions(context=None, include_hidden=True):
    if context is None:
        return list(_TOOL_DEFS)
    entries = []
    for idx, item in enumerate(_TOOL_DEFS):
        key = item[0]
        if not include_hidden and not tool_visible(context, key):
            continue
        order = _wm_get_int(context, order_prop(key), default_order_for_key(key))
        entries.append((order, idx, _customized_tool_def(context, item)))
    entries.sort(key=lambda row: (row[0], row[1]))
    return [row[2] for row in entries]


def tool_definitions(context=None, include_hidden=True):
    """Back-compatible public API used by the SU sidebar."""
    return configured_tool_definitions(context, include_hidden=include_hidden)


def _ordered_tools(context):
    tools = configured_tool_definitions(context, include_hidden=False)
    if not _grouped(context):
        return [(None, tools)]
    groups = []
    seen = set()
    for group in _GROUP_ORDER:
        items = [d for d in tools if d[4] == group]
        if items:
            groups.append((group, items))
            seen.add(group)
    for group in sorted({d[4] for d in tools if d[4] not in seen}):
        items = [d for d in tools if d[4] == group]
        if items:
            groups.append((group, items))
    return groups


def _active_tool_key(context):
    try:
        return str(context.window_manager.get("su_active_tool", ""))
    except Exception:
        return ""


def _su_mode_enabled(context):
    try:
        return bool(context.window_manager.get("su_modeling_mode_enabled", False))
    except Exception:
        return False


def _set_font(size):
    if blf is None:
        return
    try:
        blf.size(0, int(size))
    except TypeError:
        blf.size(0, int(size), 72)


def _draw_text(text, x, y, size=13, color=(1, 1, 1, 1)):
    if blf is None:
        return
    _set_font(size)
    try:
        blf.color(0, *color)
        blf.position(0, float(x), float(y), 0)
        blf.draw(0, str(text))
    except Exception:
        pass


def _draw_rect(x, y, w, h, color=(0.05, 0.06, 0.07, 0.78)):
    if draw_filled_triangles is None:
        return
    try:
        verts = [(x, y, 0), (x + w, y, 0), (x + w, y + h, 0), (x, y + h, 0)]
        draw_filled_triangles(verts, indices=[(0, 1, 2), (0, 2, 3)], color=color)
    except Exception:
        pass


def _draw_border(x, y, w, h, color=(0.25, 0.3, 0.36, 0.9)):
    if draw_polyline_2d is None:
        return
    try:
        verts = [(x, y, 0), (x + w, y, 0), (x + w, y + h, 0), (x, y + h, 0)]
        draw_polyline_2d(verts, indices=[(0, 1), (1, 2), (2, 3), (3, 0)], color=color, line_width=1.0)
    except Exception:
        pass


def _layout_metrics(context):
    show_labels = _show_labels(context)
    large = _large_icons(context)
    cols = _columns(context)
    button_h = 36 if large else 30
    button_w = 130 if show_labels else (42 if large else 36)
    gap = 4
    title_h = 24
    group_h = 18
    panel_w = cols * button_w + (cols - 1) * gap
    return {
        "show_labels": show_labels,
        "large": large,
        "cols": cols,
        "button_h": button_h,
        "button_w": button_w,
        "gap": gap,
        "title_h": title_h,
        "group_h": group_h,
        "panel_w": panel_w,
    }


def _clamp_position(context, x, top_offset):
    region = getattr(context, "region", None)
    width = int(getattr(region, "width", 1280) or 1280)
    height = int(getattr(region, "height", 720) or 720)
    metrics = _layout_metrics(context)
    max_x = max(4, width - metrics["panel_w"] - 4)
    x = max(4, min(int(x), max_x))
    max_top_offset = max(8, height - metrics["title_h"] - 4)
    top_offset = max(8, min(int(top_offset), max_top_offset))
    return x, top_offset


def _toolbar_position(context):
    x = _wm_get_int(context, TOOLBAR_X_PROP, 72)
    y = _wm_get_int(context, TOOLBAR_Y_PROP, 78)
    return _clamp_position(context, x, y)


def _layout_buttons(context):
    region = getattr(context, "region", None)
    height = int(getattr(region, "height", 720) or 720)
    metrics = _layout_metrics(context)
    button_h = metrics["button_h"]
    button_w = metrics["button_w"]
    gap = metrics["gap"]
    title_h = metrics["title_h"]
    group_h = metrics["group_h"]
    cols = metrics["cols"]
    panel_w = metrics["panel_w"]

    x, top_offset = _toolbar_position(context)
    top_y = height - top_offset
    buttons = [{
        "type": "title",
        "x": x,
        "y": top_y - title_h,
        "w": panel_w,
        "h": title_h,
        "label": "SU 工具栏",
    }]
    if _collapsed(context):
        return buttons

    y = top_y - title_h - gap
    for group, tools in _ordered_tools(context):
        if group:
            buttons.append({"type": "header", "group": group, "x": x, "y": y - group_h, "w": panel_w, "h": group_h})
            y -= group_h + 2
        for row_start in range(0, len(tools), cols):
            row_items = tools[row_start:row_start + cols]
            for c, (key, label, op, icon, group_name) in enumerate(row_items):
                bx = x + c * (button_w + gap)
                buttons.append({
                    "type": "button",
                    "key": key,
                    "label": label,
                    "op": op,
                    "icon": icon,
                    "x": bx,
                    "y": y - button_h,
                    "w": button_w,
                    "h": button_h,
                })
            y -= button_h + gap
        y -= 4
    return buttons


def draw_toolbar():
    global _LAST_BUTTONS
    if bpy is None:
        return
    context = bpy.context
    if not is_toolbar_enabled(context) or not _su_mode_enabled(context):
        _LAST_BUTTONS = []
        return
    try:
        active = _active_tool_key(context)
        show_labels = _show_labels(context)
        large = _large_icons(context)
        locked = _locked(context)
        collapsed = _collapsed(context)
        _LAST_BUTTONS = _layout_buttons(context)
        for b in _LAST_BUTTONS:
            if b["type"] == "title":
                title_bg = (0.035, 0.075, 0.11, 0.88)
                title_border = (0.12, 0.55, 0.95, 0.95) if not locked else (0.35, 0.38, 0.42, 0.9)
                _draw_rect(b["x"], b["y"], b["w"], b["h"], title_bg)
                _draw_border(b["x"], b["y"], b["w"], b["h"], title_border)
                suffix = "锁定" if locked else "拖动"
                if collapsed:
                    suffix += " / 折叠"
                _draw_text(f"SU 工具 · {suffix}", b["x"] + 7, b["y"] + 6, size=11, color=(0.86, 0.93, 1.0, 0.96))
                continue
            if b["type"] == "header":
                _draw_text(b["group"], b["x"] + 4, b["y"] + 3, size=10, color=(0.75, 0.82, 0.9, 0.92))
                continue
            is_active = b["key"] == active
            bg = (0.05, 0.12, 0.18, 0.84) if is_active else (0.04, 0.045, 0.055, 0.72)
            border = (0.1, 0.55, 0.95, 1.0) if is_active else (0.25, 0.3, 0.36, 0.78)
            text_color = (0.2, 0.8, 1.0, 1.0) if is_active else (0.92, 0.94, 0.96, 0.96)
            _draw_rect(b["x"], b["y"], b["w"], b["h"], bg)
            _draw_border(b["x"], b["y"], b["w"], b["h"], border)
            icon_size = 20 if large else 17
            _draw_text(b["icon"], b["x"] + 8, b["y"] + (8 if large else 6), size=icon_size, color=text_color)
            if show_labels:
                _draw_text(b["label"], b["x"] + (36 if large else 32), b["y"] + (11 if large else 8), size=(13 if large else 12), color=text_color)
    except Exception:
        # Never let the toolbar break active modeling tools.
        pass


def _event_inside(event, b):
    x = int(getattr(event, "mouse_region_x", -9999))
    y = int(getattr(event, "mouse_region_y", -9999))
    return b["x"] <= x <= b["x"] + b["w"] and b["y"] <= y <= b["y"] + b["h"]


def _button_under_event(context, event, type_filter=None):
    buttons = _LAST_BUTTONS or _layout_buttons(context)
    for b in buttons:
        if type_filter is not None and b.get("type") not in type_filter:
            continue
        if _event_inside(event, b):
            return b
    return None


def _begin_drag(context, event):
    global _DRAGGING, _DRAG_START_MOUSE, _DRAG_START_X, _DRAG_START_TOP_OFFSET
    if _locked(context):
        return False
    x, top_offset = _toolbar_position(context)
    _DRAGGING = True
    _DRAG_START_MOUSE = (int(getattr(event, "mouse_region_x", 0)), int(getattr(event, "mouse_region_y", 0)))
    _DRAG_START_X = x
    _DRAG_START_TOP_OFFSET = top_offset
    return True


def _update_drag(context, event):
    mx = int(getattr(event, "mouse_region_x", 0))
    my = int(getattr(event, "mouse_region_y", 0))
    sx, sy = _DRAG_START_MOUSE
    region = getattr(context, "region", None)
    height = int(getattr(region, "height", 720) or 720)
    start_top_y = height - _DRAG_START_TOP_OFFSET
    new_x = _DRAG_START_X + (mx - sx)
    new_top_y = start_top_y + (my - sy)
    new_top_offset = height - new_top_y
    new_x, new_top_offset = _clamp_position(context, new_x, new_top_offset)
    _wm_set(context, TOOLBAR_X_PROP, int(new_x))
    _wm_set(context, TOOLBAR_Y_PROP, int(new_top_offset))
    tag_redraw(context)


def handle_event(context, event):
    """Consume toolbar events.

    Return values:
    - False: event was not for the toolbar
    - "tool": a toolbar button launched another tool
    - "drag" or "ui": toolbar handled the event without switching tools
    """
    global _DRAGGING
    if bpy is None or not is_toolbar_enabled(context) or not _su_mode_enabled(context):
        return False

    etype = getattr(event, "type", "")
    value = getattr(event, "value", "")

    if _DRAGGING:
        if etype == "MOUSEMOVE":
            _update_drag(context, event)
            return "drag"
        if etype == "LEFTMOUSE" and value in {"RELEASE", "CLICK"}:
            _DRAGGING = False
            tag_redraw(context)
            return "drag"
        if etype in {"LEFTMOUSE", "MOUSEMOVE"}:
            return "drag"

    if etype == "LEFTMOUSE" and value == "PRESS":
        title = _button_under_event(context, event, {"title"})
        if title:
            if _begin_drag(context, event):
                return "drag"
            return "ui"

        b = _button_under_event(context, event, {"button"})
        if b:
            try:
                from ..mode_manager import _invoke_tool_by_idname
                ok, msg = _invoke_tool_by_idname(context, b["op"], b["key"])
                if not ok:
                    print(f"[SU Toolbar] failed to launch {b['op']}: {msg}")
            except Exception as exc:
                print(f"[SU Toolbar] click error: {exc}")
            return "tool"

    if etype == "RIGHTMOUSE" and value == "PRESS":
        b = _button_under_event(context, event, {"button"})
        if b:
            try:
                bpy.ops.su_mode.customize_toolbar_tool('INVOKE_DEFAULT', tool_key=b["key"])
            except Exception as exc:
                print(f"[SU Toolbar] customize dialog error: {exc}")
            return "ui"
        title = _button_under_event(context, event, {"title"})
        if title:
            _wm_set(context, TOOLBAR_COLLAPSED_PROP, not _collapsed(context))
            tag_redraw(context)
            return "ui"

    return False


def ensure_handler():
    global _DRAW_HANDLE
    if bpy is None or _DRAW_HANDLE is not None:
        return
    try:
        _DRAW_HANDLE = bpy.types.SpaceView3D.draw_handler_add(draw_toolbar, (), 'WINDOW', 'POST_PIXEL')
    except Exception:
        _DRAW_HANDLE = None


def remove_handler():
    global _DRAW_HANDLE, _DRAGGING
    _DRAGGING = False
    if bpy is None or _DRAW_HANDLE is None:
        return
    try:
        bpy.types.SpaceView3D.draw_handler_remove(_DRAW_HANDLE, 'WINDOW')
    except Exception:
        pass
    _DRAW_HANDLE = None


def tag_redraw(context=None):
    try:
        ctx = context or bpy.context
        for area in ctx.screen.areas:
            if area.type == 'VIEW_3D':
                area.tag_redraw()
    except Exception:
        pass


def _normalize_tool_orders(context):
    tools = configured_tool_definitions(context, include_hidden=True)
    for idx, (key, *_rest) in enumerate(tools):
        _wm_set(context, order_prop(key), (idx + 1) * 10)


def move_tool_order(context, key, direction):
    key = str(key)
    _normalize_tool_orders(context)
    tools = configured_tool_definitions(context, include_hidden=True)
    keys = [item[0] for item in tools]
    if key not in keys:
        return False
    idx = keys.index(key)
    other = idx - 1 if direction == 'UP' else idx + 1
    if other < 0 or other >= len(keys):
        return False
    cur_key = keys[idx]
    other_key = keys[other]
    cur_order = _wm_get_int(context, order_prop(cur_key), default_order_for_key(cur_key))
    other_order = _wm_get_int(context, order_prop(other_key), default_order_for_key(other_key))
    _wm_set(context, order_prop(cur_key), other_order)
    _wm_set(context, order_prop(other_key), cur_order)
    tag_redraw(context)
    return True


if bpy:
    class SU_OT_reset_toolbar_defaults(bpy.types.Operator):
        bl_idname = "su_mode.reset_toolbar_defaults"
        bl_label = "恢复默认左侧工具栏"
        bl_description = "恢复 SU 浮动主工具栏的默认位置、显示工具和样式"
        bl_options = {'REGISTER'}

        def execute(self, context):
            wm = context.window_manager
            try:
                setattr(wm, TOOLBAR_ENABLED_PROP, True)
                setattr(wm, TOOLBAR_SHOW_LABELS_PROP, True)
                setattr(wm, TOOLBAR_LARGE_ICONS_PROP, False)
                setattr(wm, TOOLBAR_GROUPED_PROP, True)
                setattr(wm, TOOLBAR_X_PROP, 72)
                setattr(wm, TOOLBAR_Y_PROP, 78)
                setattr(wm, TOOLBAR_COLUMNS_PROP, 1)
                setattr(wm, TOOLBAR_LOCKED_PROP, False)
                setattr(wm, TOOLBAR_COLLAPSED_PROP, False)
            except Exception:
                pass
            for idx, (key, label, op, icon, group) in enumerate(_TOOL_DEFS):
                try:
                    setattr(wm, visibility_prop(key), key in _DEFAULT_VISIBLE)
                    setattr(wm, label_prop(key), "")
                    setattr(wm, icon_prop(key), "")
                    setattr(wm, order_prop(key), (idx + 1) * 10)
                except Exception:
                    pass
            tag_redraw(context)
            self.report({'INFO'}, "已恢复 SU 浮动工具栏默认设置")
            return {'FINISHED'}


    class SU_OT_toolbar_move_tool(bpy.types.Operator):
        bl_idname = "su_mode.toolbar_move_tool"
        bl_label = "调整工具栏按钮顺序"
        bl_description = "在 SU 浮动工具栏中上移或下移一个工具按钮"
        bl_options = {'REGISTER'}

        tool_key: bpy.props.StringProperty(default="")
        direction: bpy.props.EnumProperty(
            items=(('UP', '上移', ''), ('DOWN', '下移', '')),
            default='UP',
        )

        def execute(self, context):
            if move_tool_order(context, self.tool_key, self.direction):
                return {'FINISHED'}
            return {'CANCELLED'}


    class SU_OT_customize_toolbar_tool(bpy.types.Operator):
        bl_idname = "su_mode.customize_toolbar_tool"
        bl_label = "自定义工具栏按钮"
        bl_description = "设置单个工具按钮是否显示、显示文字、图标字符和排序"
        bl_options = {'REGISTER'}

        tool_key: bpy.props.StringProperty(default="")

        def draw(self, context):
            layout = self.layout
            item = _tool_default(self.tool_key)
            if item is None:
                layout.label(text="未知工具")
                return
            key, default_label, op, default_icon, group = item
            wm = context.window_manager
            layout.label(text=f"工具：{default_label}")
            layout.prop(wm, visibility_prop(key), text="显示")
            layout.prop(wm, label_prop(key), text="自定义文字")
            layout.prop(wm, icon_prop(key), text="自定义图标字符")
            layout.prop(wm, order_prop(key), text="排序值")
            layout.label(text=f"默认图标：{default_icon}  |  分组：{group}")

        def invoke(self, context, event):
            return context.window_manager.invoke_props_dialog(self, width=360)

        def execute(self, context):
            tag_redraw(context)
            return {'FINISHED'}


    _CLASSES = (SU_OT_reset_toolbar_defaults, SU_OT_toolbar_move_tool, SU_OT_customize_toolbar_tool)
else:
    _CLASSES = ()


def _redraw_update(self, ctx):
    tag_redraw(ctx)


def _register_props():
    if bpy is None:
        return

    bool_props = {
        TOOLBAR_ENABLED_PROP: ("显示 SU 浮动工具栏", "在 SU Mode 视口显示可拖拽的 SketchUp 风格主工具栏", True),
        TOOLBAR_SHOW_LABELS_PROP: ("显示工具文字", "工具栏显示工具名称；关闭后只显示图标符号", True),
        TOOLBAR_LARGE_ICONS_PROP: ("大按钮", "工具栏使用更大的按钮", False),
        TOOLBAR_GROUPED_PROP: ("按分组显示", "工具栏按基础绘制、编辑变形等分组显示", True),
        TOOLBAR_LOCKED_PROP: ("锁定工具栏位置", "锁定后不能拖动浮动工具栏", False),
        TOOLBAR_COLLAPSED_PROP: ("折叠工具栏", "只显示工具栏标题条", False),
    }
    for name, (label, desc, default) in bool_props.items():
        if not hasattr(bpy.types.WindowManager, name):
            setattr(
                bpy.types.WindowManager,
                name,
                bpy.props.BoolProperty(name=label, description=desc, default=default, update=_redraw_update),
            )

    int_props = {
        TOOLBAR_X_PROP: ("工具栏 X", "SU 浮动工具栏距离视口左侧的像素位置", 72, 0, 5000),
        TOOLBAR_Y_PROP: ("工具栏顶部偏移", "SU 浮动工具栏距离视口顶部的像素偏移", 78, 0, 5000),
        TOOLBAR_COLUMNS_PROP: ("工具栏列数", "工具栏按钮列数", 1, 1, 6),
    }
    for name, (label, desc, default, min_value, max_value) in int_props.items():
        if not hasattr(bpy.types.WindowManager, name):
            setattr(
                bpy.types.WindowManager,
                name,
                bpy.props.IntProperty(name=label, description=desc, default=default, min=min_value, max=max_value, update=_redraw_update),
            )

    for idx, (key, label, op, icon, group) in enumerate(_TOOL_DEFS):
        prop_name = visibility_prop(key)
        if not hasattr(bpy.types.WindowManager, prop_name):
            setattr(
                bpy.types.WindowManager,
                prop_name,
                bpy.props.BoolProperty(
                    name=label,
                    description=f"在 SU 浮动工具栏显示/隐藏：{label}",
                    default=key in _DEFAULT_VISIBLE,
                    update=_redraw_update,
                ),
            )
        label_name = label_prop(key)
        if not hasattr(bpy.types.WindowManager, label_name):
            setattr(
                bpy.types.WindowManager,
                label_name,
                bpy.props.StringProperty(
                    name=f"{label} 自定义文字",
                    description="留空则使用默认工具名称",
                    default="",
                    update=_redraw_update,
                ),
            )
        icon_name = icon_prop(key)
        if not hasattr(bpy.types.WindowManager, icon_name):
            setattr(
                bpy.types.WindowManager,
                icon_name,
                bpy.props.StringProperty(
                    name=f"{label} 自定义图标",
                    description="输入一个 Unicode 字符或短文本；留空则使用默认图标",
                    default="",
                    update=_redraw_update,
                ),
            )
        order_name = order_prop(key)
        if not hasattr(bpy.types.WindowManager, order_name):
            setattr(
                bpy.types.WindowManager,
                order_name,
                bpy.props.IntProperty(
                    name=f"{label} 排序",
                    description="数值越小越靠前，也可使用上移/下移按钮调整",
                    default=(idx + 1) * 10,
                    min=0,
                    max=9999,
                    update=_redraw_update,
                ),
            )


def _unregister_props():
    if bpy is None:
        return
    base_props = [
        TOOLBAR_ENABLED_PROP,
        TOOLBAR_SHOW_LABELS_PROP,
        TOOLBAR_LARGE_ICONS_PROP,
        TOOLBAR_GROUPED_PROP,
        TOOLBAR_X_PROP,
        TOOLBAR_Y_PROP,
        TOOLBAR_COLUMNS_PROP,
        TOOLBAR_LOCKED_PROP,
        TOOLBAR_COLLAPSED_PROP,
    ]
    for name in base_props:
        try:
            if hasattr(bpy.types.WindowManager, name):
                delattr(bpy.types.WindowManager, name)
        except Exception:
            pass
    for key, *_ in _TOOL_DEFS:
        for prop_name in (visibility_prop(key), label_prop(key), icon_prop(key), order_prop(key)):
            try:
                if hasattr(bpy.types.WindowManager, prop_name):
                    delattr(bpy.types.WindowManager, prop_name)
            except Exception:
                pass


def register():
    if bpy is None:
        return
    _register_props()
    for cls in _CLASSES:
        try:
            bpy.utils.register_class(cls)
        except ValueError:
            pass
    ensure_handler()


def unregister():
    if bpy is None:
        return
    remove_handler()
    for cls in reversed(_CLASSES):
        try:
            bpy.utils.unregister_class(cls)
        except RuntimeError:
            pass
    _unregister_props()
