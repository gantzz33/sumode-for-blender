# su_modeling_mode/mode_manager.py
# -*- coding: utf-8 -*-
"""
SU Modeling Mode - Mode Manager v1.1 Architecture Foundation

正式版 v1.0：
- 升级版本号至 v1.0 正式发布版；
- UI面板“进入SU Mode”按钮后追加显示“(激活su快捷键)”；
- 底部增加完整的SU模式状态说明与快捷键提示。
"""

import bpy

try:
    from .preferences import get_addon_preferences, get_default_input_unit_label
except Exception:
    get_addon_preferences = None
    def get_default_input_unit_label(context=None):
        return 'mm'

try:
    from .workspace.su_viewport_style import apply_su_viewport_style
except Exception:
    apply_su_viewport_style = None

try:
    from .core import su_toolbar
except Exception:
    su_toolbar = None

SU_MODE_KEY = "su_modeling_mode_enabled"
SU_ACTIVE_TOOL_KEY = "su_active_tool"
SU_ACTIVE_TOOL_INSTANCE_KEY = "su_active_tool_instance"

_TOOL_DISPLAY_NAMES = {
    "select": "选择工具",
    "pan": "平移视图工具",
    "line": "画线工具",
    "rectangle": "矩形工具",
    "circle": "圆 / 多边形工具",
    "arc": "圆弧工具",
    "pushpull": "推拉工具",
    "batch_pushpull": "批量推拉工具",
    "move": "移动工具",
    "guide": "参考线 / 测量工具",
    "tape_measure": "卷尺工具",
    "flip": "镜像/翻转工具",
    "rotate": "旋转工具",
    "offset": "偏移工具",
    "follow_me": "路径跟随工具",
    "text3d": "3D文字工具",
    "array": "阵列工具",
    "eraser": "橡皮擦工具",
    "curve_to_mesh": "曲线转网格",
    "face_fill": "封面工具",
    "origin": "质点居中工具",
    "snap_settings": "吸附设置工具",
    "snap_test": "吸附测试工具",
    "mesh_inspect": "模型检查工具",
    "mesh_clean": "网格清理工具",
    "auto_repair": "自动修复工具",
}

_TOOL_HELP = {
    "select": [
        "单击选择对象；拖拽空白可框选。",
        "编辑模式下可选择点 / 线 / 面。",
        "Shift 可追加/反选；空白处双击退出编辑模式。",
    ],
    "pan": [
        "按 H 激活，按住鼠标左键平移视图。",
        "松开鼠标仍保持平移工具，ESC/右键退出。",
        "中键和滚轮仍使用 Blender 原生导航。",
    ],
    "line": [
        "单击起点后可连续指定下一点，闭合轮廓自动成面。",
        "Enter 结束开放折线；支持特殊点吸附、推理吸附和切分面。",
    ],
    "rectangle": [
        "单击确定第一个角点，拖动或输入尺寸完成矩形。",
        "支持特殊点吸附。",
    ],
    "circle": [
        "激活后可输入段数，Enter 后输入半径。",
        "不输入段数时使用默认段数。",
    ],
    "arc": [
        "使用圆弧工具绘制曲线。",
        "真实特殊点吸附优先，Z 轴推理作为补充。",
    ],
    "pushpull": [
        "选择面后拖动或输入距离完成推拉。",
        "单面推拉保持 v1.5.27 行为基线。",
    ],
    "batch_pushpull": [
        "先选择一个或多个面，再使用批量推拉。",
        "每个面沿自己的法向推拉，并支持数字输入。",
        "批量推拉不继承普通推拉工具，避免影响原工具激活。",
    ],
    "move": [
        "Ctrl 单击切换复制模式，鼠标 HUD 显示 +。",
        "支持输入距离；复制后可输入 *n/xn 或 /n。",
        "支持特殊点吸附和 X/Y/Z 锁轴。",
    ],
    "guide": [
        "单击两点测量距离；可选择是否创建参考线。",
        "点到对象边/边中点后拖动，可创建平行偏移参考线。",
        "Ctrl 切换创建参考线/仅测量；参考线支持双向吸附。",
    ],
    "tape_measure": [
        "SU 风格卷尺：两点测量距离，也可输入精确距离。",
        "点到边/边中点后拖出平行参考线。",
        "Ctrl 切换创建参考线 / 仅测量。",
    ],
    "flip": [
        "选中对象后按红/绿/蓝方向一次性翻转。",
        "Ctrl 单击切换复制翻转，Alt 切换世界/本地轴。",
        "这是 SU Flip 逻辑，不是 Blender Mirror Modifier。",
    ],
    "rotate": [
        "点击旋转中心，再点击参考方向和目标方向。",
        "量角器会根据面法向自动变成红/绿/蓝/灰色。",
        "Ctrl 单击切换复制旋转，复制后支持 *n 和 /n。",
    ],
    "offset": [
        "鼠标在面内为向内偏移，在面外为向外偏移。",
        "支持数字输入和连续偏移。",
    ],
    "follow_me": [
        "先选择连续路径，再点击一个面作为轮廓沿路径扫掠。",
        "底层使用 Blender 原生 Curve bevel object，默认转为 Mesh。",
        "第一版支持 Mesh 边、Curve 和圆弧作为预选路径。",
    ],
    "text3d": [
        "创建增强 3D 文字：每个字符都是 Blender 原生 Text 对象。",
        "支持全局字间距、行间距、厚度、倒角和左/中/右对齐。",
        "单字大小可用 1,1.2,0.8 或 2=1.5 这类倍率输入调整。",
    ],
    "array": [
        "对选中对象执行阵列复制。",
        "复杂阵列仍可使用 Blender 阵列修改器。",
    ],
    "eraser": [
        "用于删除边 / 面 / 对象。",
    ],
    "curve_to_mesh": [
        "将曲线对象转换为网格。",
        "适合圆弧 / 曲线完成后继续编辑。",
    ],
    "face_fill": [
        "对边界进行封面。",
    ],
    "origin": [
        "把对象原点移动到模型中心。",
    ],
    "snap_settings": [
        "调整全局吸附开关和吸附半径。",
    ],
    "snap_test": [
        "用于检查吸附点是否被正确识别。",
    ],
    "mesh_inspect": [
        "检查重复点、退化边、非流形等问题。",
    ],
    "mesh_clean": [
        "清理网格中的重复点和退化结构。",
    ],
    "auto_repair": [
        "自动执行常用模型修复操作。",
    ],
    "default": [
        "选择左侧工具开始操作。",
        "当前工具会在这里显示对应说明。",
    ],
}

_VALID_TOOL_KEYS = set(_TOOL_DISPLAY_NAMES.keys())


def _normalize_tool_key(value):
    if value is None:
        return ""
    key = str(value)
    if key in _VALID_TOOL_KEYS:
        return key

    op_to_key = {
        "su_mode.select_tool": "select",
        "su_mode.pan_tool": "pan",
        "su_mode.line_tool": "line",
        "su_mode.rectangle_tool": "rectangle",
        "su_mode.circle_tool": "circle",
        "su_mode.arc_tool": "arc",
        "su_mode.arc_tool_panel_button": "arc",
        "su_mode.pushpull_tool": "pushpull",
        "su_mode.batch_pushpull_tool": "batch_pushpull",
        "su_mode.move_tool": "move",
        "su_mode.guide_tool": "guide",
        "su_mode.tape_measure_tool": "tape_measure",
        "su_mode.flip_tool": "flip",
        "su_mode.rotate_tool": "rotate",
        "su_mode.offset_tool": "offset",
        "su_mode.follow_me_tool": "follow_me",
        "su_mode.text3d_tool": "text3d",
        "su_mode.text3d_edit": "text3d",
        "su_mode.text3d_set_char_size": "text3d",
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

    if key in op_to_key:
        return op_to_key[key]

    for k, display in _TOOL_DISPLAY_NAMES.items():
        if key == display:
            return k

    return ""


def is_su_mode_enabled(context):
    try:
        return bool(context.window_manager.get(SU_MODE_KEY, False))
    except Exception:
        return False


def set_su_mode_enabled(context, value):
    try:
        context.window_manager[SU_MODE_KEY] = bool(value)
    except Exception:
        pass


def get_active_tool_key(context):
    try:
        raw = context.window_manager.get(SU_ACTIVE_TOOL_KEY, "")
        key = _normalize_tool_key(raw)
        if raw and key == "":
            context.window_manager[SU_ACTIVE_TOOL_KEY] = ""
        return key
    except Exception:
        return ""


def set_active_tool_key(context, key):
    normalized = _normalize_tool_key(key)
    try:
        context.window_manager[SU_ACTIVE_TOOL_KEY] = normalized
    except Exception:
        pass


def clear_active_tool(context):
    set_active_tool_key(context, "")
    try:
        context.window_manager[SU_ACTIVE_TOOL_INSTANCE_KEY] = ""
    except Exception:
        pass
    try:
        context.workspace.status_text_set(None)
    except Exception:
        pass
    try:
        for area in context.screen.areas:
            if area.type == 'VIEW_3D':
                area.tag_redraw()
    except Exception:
        pass


def _operator_exists(op_idname):
    try:
        namespace, name = op_idname.split(".", 1)
        op_group = getattr(bpy.ops, namespace)
        getattr(op_group, name)
        return True
    except Exception:
        return False


def _invoke_tool_by_idname(context, op_idname, tool_key):
    op_idname = str(op_idname or "")
    tool_key = _normalize_tool_key(tool_key)

    if not op_idname:
        return False, "工具 id 为空"

    # 切换工具前先清理旧 Modal/HUD 状态，避免状态文字和 Overlay 残留重叠。
    clear_active_tool(context)
    set_active_tool_key(context, tool_key)

    if not _operator_exists(op_idname):
        return False, f"工具未注册：{op_idname}"

    try:
        namespace, name = op_idname.split(".", 1)
        op_group = getattr(bpy.ops, namespace)
        op = getattr(op_group, name)
        op('INVOKE_DEFAULT')
        return True, ""
    except Exception as e:
        return False, f"启动工具失败：{e}"


class SU_OT_clear_tool_state(bpy.types.Operator):
    bl_idname = "su_mode.clear_tool_state"
    bl_label = "清除当前工具状态"
    bl_description = "清除 SU 面板当前工具状态；不会删除模型"
    bl_options = {'REGISTER'}

    def execute(self, context):
        clear_active_tool(context)
        try:
            context.workspace.status_text_set("SU 当前工具状态已清除")
            for area in context.screen.areas:
                area.tag_redraw()
        except Exception:
            pass
        return {'FINISHED'}


class SU_OT_arc_tool_panel_button(bpy.types.Operator):
    bl_idname = "su_mode.arc_tool_panel_button"
    bl_label = "圆弧工具"
    bl_description = "启动圆弧工具"
    bl_options = {'REGISTER'}

    def execute(self, context):
        set_active_tool_key(context, "arc")
        if not _operator_exists("su_mode.arc_tool"):
            self.report({'ERROR'}, "圆弧工具未注册。请检查 tools/arc_tool.py。")
            return {'CANCELLED'}
        try:
            bpy.ops.su_mode.arc_tool('INVOKE_DEFAULT')
            return {'FINISHED'}
        except Exception as e:
            self.report({'ERROR'}, f"启动圆弧工具失败: {e}")
            return {'CANCELLED'}


class SU_OT_tool_proxy(bpy.types.Operator):
    bl_idname = "su_mode.tool_proxy"
    bl_label = "SU Tool Proxy"
    bl_description = "启动工具并更新面板当前工具状态"
    bl_options = {'REGISTER'}

    op_idname: bpy.props.StringProperty(default="")
    tool_key: bpy.props.StringProperty(default="")

    def execute(self, context):
        ok, msg = _invoke_tool_by_idname(context, self.op_idname, self.tool_key)
        if ok:
            return {'FINISHED'}
        self.report({'ERROR'}, msg)
        return {'CANCELLED'}


def _proxy_operator(layout, op_idname, text, icon, tool_key):
    row = layout.row(align=True)
    op = row.operator("su_mode.tool_proxy", text=text, icon=icon)
    op.op_idname = str(op_idname)
    op.tool_key = str(tool_key)
    return op


def _wm_bool(context, name, default=True):
    wm = getattr(context, "window_manager", None)
    try:
        return bool(getattr(wm, name))
    except Exception:
        try:
            return bool(wm.get(name, default))
        except Exception:
            return bool(default)


def _draw_collapsible_box(layout, context, prop_name, title, icon='TRIA_RIGHT', default=True):
    """Draw a collapsible section header and return inner box when open.

    Sidebar groups are intentionally collapsed/expanded in WindowManager rather
    than add-on preferences: this is UI state, not project data.
    """
    wm = context.window_manager
    open_state = _wm_bool(context, prop_name, default=default)
    box = layout.box()
    row = box.row(align=True)
    try:
        row.prop(wm, prop_name, text='', icon='TRIA_DOWN' if open_state else 'TRIA_RIGHT', emboss=False)
    except Exception:
        pass
    row.label(text=title, icon=icon)
    if not open_state:
        return None
    return box


def _draw_proxy_group(layout, context, prop_name, title, items, icon='TOOL_SETTINGS', default=True):
    box = _draw_collapsible_box(layout, context, prop_name, title, icon=icon, default=default)
    if box is None:
        return
    col = box.column(align=True)
    for op_idname, text, icon_name, tool_key in items:
        _proxy_operator(col, op_idname, text, icon_name, tool_key)


def _draw_tool_help(layout, context):
    active_key = get_active_tool_key(context)
    box = layout.box()
    box.label(text="当前工具帮助：")

    if not active_key:
        box.label(text="当前工具：未激活")
        help_lines = _TOOL_HELP.get("default", [])
    else:
        display = _TOOL_DISPLAY_NAMES.get(active_key, "未激活")
        box.label(text=f"当前工具：{display}")
        help_lines = _TOOL_HELP.get(active_key, _TOOL_HELP.get("default", []))

    for line in help_lines[:3]:
        box.label(text=line)


class SU_OT_toggle_mode(bpy.types.Operator):
    bl_idname = "su_mode.toggle_mode"
    bl_label = "Toggle SU Modeling Mode"
    bl_description = "开启或关闭 SketchUp 风格建模模式"
    bl_options = {'REGISTER'}

    def execute(self, context):
        enabled = not is_su_mode_enabled(context)
        set_su_mode_enabled(context, enabled)

        if enabled:
            bpy.ops.su_mode.event_router('INVOKE_DEFAULT')
            try:
                if su_toolbar is not None:
                    su_toolbar.ensure_handler()
                    su_toolbar.tag_redraw(context)
            except Exception:
                pass
            print("[SU ModeManager] SU Modeling Mode: ON (Router Active)")
            context.workspace.status_text_set("SU Mode 运行中｜Space/H/L/R/C/A/P/M/F/E")
        else:
            clear_active_tool(context)
            try:
                if su_toolbar is not None:
                    su_toolbar.tag_redraw(context)
            except Exception:
                pass
            print("[SU ModeManager] SU Modeling Mode: OFF")
            context.workspace.status_text_set(None)

        try:
            for area in context.screen.areas:
                area.tag_redraw()
        except Exception:
            pass

        return {'FINISHED'}


class SU_OT_switch_workspace_button(bpy.types.Operator):
    bl_idname = "su_mode.switch_workspace_button"
    bl_label = "进入 SU Modeling 工作区"
    bl_description = "创建或切换到专用 SU Modeling 工作区"
    bl_options = {'REGISTER'}

    def execute(self, context):
        try:
            bpy.ops.su_mode.switch_workspace()
            return {'FINISHED'}
        except Exception as e:
            self.report({'ERROR'}, f"切换 SU 工作区失败: {e}")
            return {'CANCELLED'}


class SU_OT_apply_viewport_defaults(bpy.types.Operator):
    bl_idname = "su_mode.apply_viewport_defaults"
    bl_label = "应用 SU 视图设置"
    bl_description = "立即把 SU 工作区的基面、XYZ 轴、线框等视图设置应用到当前视图"
    bl_options = {'REGISTER'}

    def execute(self, context):
        if apply_su_viewport_style is None:
            self.report({'ERROR'}, "视图设置模块未加载")
            return {'CANCELLED'}
        try:
            ok = apply_su_viewport_style(context)
            if ok:
                self.report({'INFO'}, "已应用 SU 视图设置")
                return {'FINISHED'}
        except Exception as e:
            self.report({'ERROR'}, f"应用 SU 视图设置失败: {e}")
            return {'CANCELLED'}
        self.report({'WARNING'}, "当前没有可应用的 VIEW_3D 视图")
        return {'CANCELLED'}


class SU_OT_exit_mode(bpy.types.Operator):
    bl_idname = "su_mode.exit_mode"
    bl_label = "Exit SU Modeling Mode"
    bl_description = "退出 SU 建模模式并释放当前工具"
    bl_options = {'REGISTER'}

    def execute(self, context):
        set_su_mode_enabled(context, False)
        clear_active_tool(context)
        context.workspace.status_text_set(None)

        try:
            for area in context.screen.areas:
                area.tag_redraw()
        except Exception:
            pass
        return {'FINISHED'}


class SU_VIEW3D_PT_mode_panel(bpy.types.Panel):
    bl_label = "SU Modeling Mode"
    bl_idname = "SU_VIEW3D_PT_mode_panel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "SU Mode"

    def draw(self, context):
        layout = self.layout
        enabled = is_su_mode_enabled(context)

        col = layout.column(align=True)
        if enabled:
            col.operator("su_mode.toggle_mode", text="退出 SU Mode", icon="CHECKBOX_HLT")
        else:
            # 按钮名称已按要求追加 (激活su快捷键)
            col.operator("su_mode.toggle_mode", text="激活 SU 快捷键", icon="CHECKBOX_DEHLT")

        layout.separator()
        layout.operator("su_mode.switch_workspace_button", text="创建 / 进入 SU Modeling 工作区", icon="WINDOW")

        prefs = get_addon_preferences(context) if get_addon_preferences else None
        settings_box = _draw_collapsible_box(layout, context, "su_panel_show_workspace_settings", "工作区 / 单位设置", icon="PREFERENCES", default=False)
        if settings_box is not None:
            if prefs:
                settings_box.prop(prefs, "auto_restore_workspace", text="启动时自动恢复 SU 工作区")
                settings_box.prop(prefs, "auto_switch_workspace_on_startup", text="启动时自动切换")
                settings_box.prop(prefs, "show_su_wire_overlay", text="默认显示几何线框")
                settings_box.prop(prefs, "auto_disable_wire_overlay_on_complex_scene", text="复杂场景自动关闭线框")
                settings_box.prop(prefs, "wire_opacity", text="线框强度")
                settings_box.prop(prefs, "show_su_cavity", text="启用凹凸阴影")
                settings_box.prop(prefs, "hide_su_floor_grid_by_default", text="默认关闭基面")
                settings_box.prop(prefs, "show_su_xyz_axes", text="默认显示 XYZ 轴")
                settings_box.prop(prefs, "default_input_unit", text="默认输入单位")
                settings_box.separator()
                settings_box.label(text="一键进入 / 退出快捷键")
                settings_box.prop(prefs, "toggle_shortcut_enabled", text="启用一键切换")
                row = settings_box.row(align=True)
                row.prop(prefs, "toggle_shortcut_ctrl", text="Ctrl", toggle=True)
                row.prop(prefs, "toggle_shortcut_shift", text="Shift", toggle=True)
                row.prop(prefs, "toggle_shortcut_alt", text="Alt", toggle=True)
                settings_box.prop(prefs, "toggle_shortcut_key", text="主键")
                settings_box.prop(prefs, "toggle_shortcut_restore_workspace", text="退出时返回原工作区")
            row = settings_box.row(align=True)
            row.operator("su_mode.apply_unit_settings", text="应用单位", icon="SCENE_DATA")
            row.operator("su_mode.apply_viewport_defaults", text="应用视图", icon="HIDE_OFF")
            row.operator("su_mode.ensure_workspace_persistent", text="自动恢复", icon="FILE_REFRESH")
            try:
                settings_box.operator("su_mode.refresh_toggle_shortcut_keymap", text="应用一键快捷键", icon="KEYINGSET")
            except Exception:
                pass

        layout.separator()

        toolbar_box = _draw_collapsible_box(layout, context, "su_panel_show_left_toolbar_settings", "左侧主工具栏自定义", icon="TOOL_SETTINGS", default=False)
        if toolbar_box is not None:
            if su_toolbar is not None:
                wm = context.window_manager
                toolbar_box.prop(wm, "su_left_toolbar_enabled", text="显示 SU 浮动主工具栏")
                row = toolbar_box.row(align=True)
                row.prop(wm, "su_left_toolbar_show_labels", text="显示文字")
                row.prop(wm, "su_left_toolbar_large_icons", text="大按钮")
                row.prop(wm, "su_left_toolbar_grouped", text="按分组")
                row = toolbar_box.row(align=True)
                row.prop(wm, "su_left_toolbar_locked", text="锁定位置")
                row.prop(wm, "su_left_toolbar_collapsed", text="折叠")
                row = toolbar_box.row(align=True)
                row.prop(wm, "su_left_toolbar_x", text="X")
                row.prop(wm, "su_left_toolbar_y", text="顶部偏移")
                row.prop(wm, "su_left_toolbar_columns", text="列")
                toolbar_box.label(text="提示：拖动标题栏移动；右键工具按钮可快速编辑。")
                toolbar_box.operator("su_mode.reset_toolbar_defaults", text="恢复默认工具栏", icon="FILE_REFRESH")

                groups = {}
                try:
                    tool_defs = su_toolbar.configured_tool_definitions(context, include_hidden=True)
                except Exception:
                    tool_defs = su_toolbar.tool_definitions(context, include_hidden=True)
                for key, label, op_idname, icon_text, group in tool_defs:
                    groups.setdefault(group, []).append((key, label, icon_text))
                for group_name in ("基础绘制", "编辑变形", "辅助测量", "曲线/网格", "诊断修复"):
                    items = groups.get(group_name, [])
                    if not items:
                        continue
                    sub = toolbar_box.box()
                    sub.label(text=group_name)
                    for key, label, icon_text in items:
                        row = sub.row(align=True)
                        try:
                            row.prop(wm, su_toolbar.visibility_prop(key), text="")
                        except Exception:
                            pass
                        up = row.operator("su_mode.toolbar_move_tool", text="", icon="TRIA_UP")
                        up.tool_key = key
                        up.direction = 'UP'
                        down = row.operator("su_mode.toolbar_move_tool", text="", icon="TRIA_DOWN")
                        down.tool_key = key
                        down.direction = 'DOWN'
                        row.label(text=f"{icon_text} {label}")
                        edit = row.operator("su_mode.customize_toolbar_tool", text="", icon="GREASEPENCIL")
                        edit.tool_key = key

                        detail = sub.column(align=True)
                        try:
                            detail.prop(wm, su_toolbar.label_prop(key), text="显示文字")
                            detail.prop(wm, su_toolbar.icon_prop(key), text="Icon")
                            detail.prop(wm, su_toolbar.order_prop(key), text="排序")
                        except Exception:
                            pass
            else:
                toolbar_box.label(text="左侧工具栏模块未加载")

        layout.separator()

        _draw_proxy_group(layout, context, "su_panel_show_basic_tools", "基础建模", [
            ("su_mode.select_tool", "选择工具", "RESTRICT_SELECT_OFF", "select"),
            ("su_mode.pan_tool", "平移视图工具", "VIEW_PAN", "pan"),
            ("su_mode.line_tool", "画线工具（吸附+切面）", "GREASEPENCIL", "line"),
            ("su_mode.rectangle_tool", "矩形工具（吸附）", "MESH_PLANE", "rectangle"),
            ("su_mode.circle_tool", "圆 / 多边形工具（吸附）", "MESH_CIRCLE", "circle"),
            ("su_mode.arc_tool_panel_button", "圆弧工具（吸附）", "OUTLINER_OB_CURVE", "arc"),
        ])

        _draw_proxy_group(layout, context, "su_panel_show_edit_tools", "编辑 / 变形", [
            ("su_mode.pushpull_tool", "推拉工具", "MOD_SOLIDIFY", "pushpull"),
            ("su_mode.batch_pushpull_tool", "批量推拉工具", "MESH_CUBE", "batch_pushpull"),
            ("su_mode.move_tool", "移动工具（复制/阵列）", "EMPTY_ARROWS", "move"),
            ("su_mode.flip_tool", "镜像/翻转工具", "MOD_MIRROR", "flip"),
            ("su_mode.rotate_tool", "旋转工具（复制/阵列）", "DRIVER_ROTATIONAL_DIFFERENCE", "rotate"),
            ("su_mode.offset_tool", "偏移工具", "MOD_SOLIDIFY", "offset"),
            ("su_mode.follow_me_tool", "路径跟随工具", "MOD_CURVE", "follow_me"),
            ("su_mode.array_tool", "阵列工具", "MOD_ARRAY", "array"),
            ("su_mode.eraser_tool", "橡皮擦工具", "X", "eraser"),
        ])

        guide_box = _draw_collapsible_box(layout, context, "su_panel_show_guide_settings", "参考线 / 测量工具设置", icon="EMPTY_AXIS", default=True)
        if guide_box is not None:
            row = guide_box.row(align=True)
            row.operator("su_mode.guide_tool", text="参考线 / 测量", icon="EMPTY_AXIS")
            row.operator("su_mode.tape_measure_tool", text="卷尺", icon="DRIVER_DISTANCE")
            row.operator("su_mode.toggle_guides", text="显示/隐藏", icon="HIDE_OFF")
            try:
                guide_box.prop(context.window_manager, "su_guide_color", text="完成后参考线颜色")
                try:
                    guide_box.prop(context.window_manager, "su_guide_create_on_confirm", text="确认时创建参考线")
                except Exception:
                    pass
            except Exception:
                guide_box.label(text="完成后参考线颜色属性未注册")
            row = guide_box.row(align=True)
            row.operator("su_mode.apply_guide_color", text="应用到完成后的参考线", icon="COLOR")
            row.operator("su_mode.refresh_guide_visuals", text="刷新显示", icon="FILE_REFRESH")
            row.operator("su_mode.clear_guides", text="清除参考线", icon="TRASH")

        _draw_proxy_group(layout, context, "su_panel_show_curve_mesh_tools", "曲线 / 网格", [
            ("su_mode.text3d_tool", "3D文字工具", "TEXT", "text3d"),
            ("su_mode.text3d_edit", "编辑3D文字", "GREASEPENCIL", "text3d"),
            ("su_mode.curve_to_mesh_tool", "曲线转网格", "OUTLINER_OB_CURVE", "curve_to_mesh"),
            ("su_mode.face_fill_tool", "封面工具", "FACESEL", "face_fill"),
            ("su_mode.origin_tool", "质点居中工具", "OBJECT_ORIGIN", "origin"),
        ])

        _draw_proxy_group(layout, context, "su_panel_show_diagnostics_tools", "诊断 / 修复", [
            ("su_mode.mesh_inspect_tool", "模型检查工具", "VIEWZOOM", "mesh_inspect"),
            ("su_mode.mesh_clean_tool", "网格清理工具", "BRUSH_DATA", "mesh_clean"),
            ("su_mode.auto_repair_tool", "自动修复工具", "MODIFIER", "auto_repair"),
        ])

        help_box = _draw_collapsible_box(layout, context, "su_panel_show_tool_help", "当前工具帮助", icon="QUESTION", default=True)
        if help_box is not None:
            _draw_tool_help(help_box, context)
        layout.separator()

        # 底部的详细说明与快捷键映射提示区
        hint_box = _draw_collapsible_box(layout, context, "su_panel_show_shortcut_help", "说明 / 快捷键", icon="INFO", default=False)
        if hint_box is not None:
            hint_box.label(text="进入模式后将自动接管以下快捷键：")
            hint_box.label(text="  Space:选择 | H:平移 | L:画线 | R:矩形")
            hint_box.label(text="  C:圆多边形 | A:圆弧 | P:推拉")
            hint_box.label(text="  M:移动 | Q:旋转 | F:偏移 | T:测量 | E:橡皮擦")
            hint_box.label(text="提示：退出SU Mode后将100%恢复Blender原生按键。")
            hint_box.label(text=f"当前默认输入单位：{get_default_input_unit_label(context)}")

        layout.separator()

        status_box = _draw_collapsible_box(layout, context, "su_panel_show_status", "状态", icon="INFO", default=False)
        if status_box is not None:
            status_box.label(text=f"SU Mode: {'ON' if enabled else 'OFF'}")

            active_key = get_active_tool_key(context)
            display = _TOOL_DISPLAY_NAMES.get(active_key, "None" if not active_key else "未激活")
            status_box.label(text=f"当前工具: {display}")


_PANEL_BOOL_PROPS = {
    "su_panel_show_workspace_settings": False,
    "su_panel_show_left_toolbar_settings": False,
    "su_panel_show_basic_tools": True,
    "su_panel_show_edit_tools": True,
    "su_panel_show_guide_settings": True,
    "su_panel_show_curve_mesh_tools": False,
    "su_panel_show_diagnostics_tools": False,
    "su_panel_show_tool_help": True,
    "su_panel_show_shortcut_help": False,
    "su_panel_show_status": False,
}


def _register_panel_props():
    for name, default in _PANEL_BOOL_PROPS.items():
        if hasattr(bpy.types.WindowManager, name):
            continue
        setattr(
            bpy.types.WindowManager,
            name,
            bpy.props.BoolProperty(
                name=name,
                description="SU Mode 面板折叠/展开状态",
                default=bool(default),
            ),
        )


def _unregister_panel_props():
    for name in _PANEL_BOOL_PROPS.keys():
        try:
            if hasattr(bpy.types.WindowManager, name):
                delattr(bpy.types.WindowManager, name)
        except Exception:
            pass

_CLASSES = (
    SU_OT_clear_tool_state,
    SU_OT_arc_tool_panel_button,
    SU_OT_switch_workspace_button,
    SU_OT_apply_viewport_defaults,
    SU_OT_tool_proxy,
    SU_OT_toggle_mode,
    SU_OT_exit_mode,
    SU_VIEW3D_PT_mode_panel,
)

def register():
    _register_panel_props()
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
    _unregister_panel_props()
