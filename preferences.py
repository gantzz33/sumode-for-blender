# -*- coding: utf-8 -*-
"""Add-on preferences and unit helpers for SU Modeling Mode."""

try:
    import bpy
except Exception:  # Allows limited unit tests outside Blender.
    bpy = None

ADDON_ID = __package__ or "su_modeling_mode"

UNIT_ITEMS = (
    ('MM', '毫米 mm', '无单位数字按毫米解析，例如 3000 = 3000mm = 3m'),
    ('CM', '厘米 cm', '无单位数字按厘米解析，例如 300 = 300cm = 3m'),
    ('M', '米 m', '无单位数字按米解析，例如 3 = 3m'),
)

TOGGLE_SHORTCUT_KEY_ITEMS = (
    ('F5', 'F5', 'F5'),
    ('F6', 'F6', 'F6'),
    ('F7', 'F7', 'F7'),
    ('F8', 'F8', 'F8'),
    ('F9', 'F9', 'F9'),
    ('F10', 'F10', 'F10'),
    ('F11', 'F11', 'F11'),
    ('F12', 'F12', 'F12'),
    ('A', 'A', 'A'),
    ('B', 'B', 'B'),
    ('C', 'C', 'C'),
    ('D', 'D', 'D'),
    ('E', 'E', 'E'),
    ('F', 'F', 'F'),
    ('G', 'G', 'G'),
    ('H', 'H', 'H'),
    ('I', 'I', 'I'),
    ('J', 'J', 'J'),
    ('K', 'K', 'K'),
    ('L', 'L', 'L'),
    ('M', 'M', 'M'),
    ('N', 'N', 'N'),
    ('O', 'O', 'O'),
    ('P', 'P', 'P'),
    ('Q', 'Q', 'Q'),
    ('R', 'R', 'R'),
    ('S', 'S', 'S'),
    ('T', 'T', 'T'),
    ('U', 'U', 'U'),
    ('V', 'V', 'V'),
    ('W', 'W', 'W'),
    ('X', 'X', 'X'),
    ('Y', 'Y', 'Y'),
    ('Z', 'Z', 'Z'),
)

SCENE_LENGTH_UNITS = {
    'MM': 'MILLIMETERS',
    'CM': 'CENTIMETERS',
    'M': 'METERS',
}

_UNIT_TO_METERS = {
    'MM': 0.001,
    'CM': 0.01,
    'M': 1.0,
}


def get_addon_preferences(context=None):
    if bpy is None:
        return None
    try:
        prefs = (context.preferences if context else bpy.context.preferences)
        return prefs.addons[ADDON_ID].preferences
    except Exception:
        # During local development the add-on may be imported as a nested module.
        try:
            for key, addon in bpy.context.preferences.addons.items():
                if key.endswith('su_modeling_mode'):
                    return addon.preferences
        except Exception:
            pass
    return None


def get_default_input_unit(context=None):
    prefs = get_addon_preferences(context)
    unit = getattr(prefs, 'default_input_unit', 'MM') if prefs else 'MM'
    return unit if unit in _UNIT_TO_METERS else 'MM'


def get_default_input_unit_label(context=None):
    return {'MM': 'mm', 'CM': 'cm', 'M': 'm'}.get(get_default_input_unit(context), 'mm')


def unit_to_meters_factor(unit=None, context=None):
    unit = unit or get_default_input_unit(context)
    return _UNIT_TO_METERS.get(unit, 0.001)


def parse_length_value(value, context=None, default_unit=None):
    """Parse a SketchUp-like length string and return meters.

    Supported examples:
    - 3000, 3000mm
    - 300cm
    - 3m
    - -200
    - 1.5
    Unsuffixed numbers use the add-on default input unit.
    """
    if value is None:
        return None
    text = str(value).strip().lower().replace(' ', '')
    if not text:
        return None

    suffix_unit = None
    for suffix, unit in (('毫米', 'MM'), ('厘米', 'CM'), ('米', 'M'), ('mm', 'MM'), ('cm', 'CM'), ('m', 'M'), ('c', 'CM')):
        if text.endswith(suffix):
            suffix_unit = unit
            text = text[:-len(suffix)]
            break

    try:
        number = float(text)
    except Exception:
        return None

    unit = suffix_unit or default_unit or get_default_input_unit(context)
    return number * unit_to_meters_factor(unit, context)


def format_length_value(value_m, context=None, precision=0):
    unit = get_default_input_unit(context)
    factor = unit_to_meters_factor(unit, context)
    label = get_default_input_unit_label(context)
    if factor <= 0:
        factor = 0.001
    value = float(value_m) / factor
    if precision <= 0:
        return f"{value:.0f}{label}"
    return f"{value:.{precision}f}{label}"


def apply_unit_settings_to_scene(context=None):
    if bpy is None:
        return False
    context = context or bpy.context
    prefs = get_addon_preferences(context)
    scene = getattr(context, 'scene', None)
    if scene is None:
        return False
    unit = getattr(prefs, 'default_input_unit', 'MM') if prefs else 'MM'
    try:
        scene.unit_settings.system = 'METRIC'
        scene.unit_settings.length_unit = SCENE_LENGTH_UNITS.get(unit, 'MILLIMETERS')
        scene.unit_settings.scale_length = 1.0
        return True
    except Exception as exc:
        print(f"[SU Preferences] apply_unit_settings_to_scene failed: {exc}")
        return False


def _refresh_toggle_shortcut_keymap(_self=None, _context=None):
    """Best-effort refresh for the user-configurable SU session shortcut."""
    if bpy is None:
        return
    try:
        from .workspace import su_keymap
        su_keymap.refresh_keymaps()
    except Exception as exc:
        # Preference updates can fire during add-on registration/reload before
        # the workspace module is fully available. The keymap is refreshed
        # again from workspace.su_keymap.register().
        print(f"[SU Preferences] shortcut keymap refresh deferred: {exc}")


if bpy:
    class SUModelingPreferences(bpy.types.AddonPreferences):
        bl_idname = ADDON_ID

        default_input_unit: bpy.props.EnumProperty(
            name='默认输入单位',
            description='未输入单位后缀时，画线、矩形、圆、偏移、推拉等工具按此单位解析数值',
            items=UNIT_ITEMS,
            default='MM',
        )

        auto_restore_workspace: bpy.props.BoolProperty(
            name='启动时自动恢复 SU Modeling 工作区',
            description='Blender 启动或重新打开文件后，自动确保 SU Modeling 工作区存在。关闭后仅在点击按钮时创建',
            default=True,
        )

        auto_disable_wire_overlay_on_complex_scene: bpy.props.BoolProperty(
            name='复杂场景自动关闭全局线框',
            description='进入 SU 工作区时，如果当前场景较复杂，则自动跳过全场线框叠加以保持视口流畅',
            default=True,
        )

        auto_switch_workspace_on_startup: bpy.props.BoolProperty(
            name='启动时自动切换到 SU Modeling 工作区',
            description='启用后，启动 Blender 时不仅创建工作区，还会自动切换到 SU Modeling 工作区',
            default=False,
        )

        remove_timeline_in_su_workspace: bpy.props.BoolProperty(
            name='SU 工作区隐藏时间轴',
            description='创建或进入 SU Modeling 工作区时，自动关闭时间轴区域，保留更大的建模视口',
            default=True,
        )

        show_su_wire_overlay: bpy.props.BoolProperty(
            name='SU 工作区默认显示几何线框',
            description='进入 SU Modeling 工作区时，默认开启视口线框叠加，便于观察切面和拓扑线',
            default=False,
        )

        hide_su_floor_grid_by_default: bpy.props.BoolProperty(
            name='SU 工作区默认关闭基面',
            description='进入 SU Modeling 工作区时，默认关闭 Blender 地面网格/基面显示，让视口更接近 SketchUp 建模视图',
            default=True,
        )

        show_su_xyz_axes: bpy.props.BoolProperty(
            name='SU 工作区默认显示 XYZ 轴',
            description='进入 SU Modeling 工作区时，默认显示 X/Y/Z 轴辅助线',
            default=True,
        )

        wire_opacity: bpy.props.FloatProperty(
            name='线框显示强度',
            description='SU 工作区线框叠加显示强度。复杂模型建议保持较低数值',
            default=0.35,
            min=0.0,
            max=1.0,
        )

        show_su_cavity: bpy.props.BoolProperty(
            name='SU 工作区启用凹凸阴影',
            description='进入 SU 工作区时启用 Blender Cavity 视图效果；复杂模型建议关闭',
            default=False,
        )

        toggle_shortcut_enabled: bpy.props.BoolProperty(
            name='启用一键切换快捷键',
            description='按下该快捷键时，同时创建/进入 SU Modeling 工作区并激活 SU 快捷键；再次按下则退出 SU Mode',
            default=True,
            update=_refresh_toggle_shortcut_keymap,
        )

        toggle_shortcut_key: bpy.props.EnumProperty(
            name='一键切换主键',
            description='SU Modeling 一键进入/退出使用的主按键',
            items=TOGGLE_SHORTCUT_KEY_ITEMS,
            default='F8',
            update=_refresh_toggle_shortcut_keymap,
        )

        toggle_shortcut_ctrl: bpy.props.BoolProperty(
            name='Ctrl',
            description='一键切换快捷键是否需要 Ctrl',
            default=False,
            update=_refresh_toggle_shortcut_keymap,
        )

        toggle_shortcut_shift: bpy.props.BoolProperty(
            name='Shift',
            description='一键切换快捷键是否需要 Shift',
            default=False,
            update=_refresh_toggle_shortcut_keymap,
        )

        toggle_shortcut_alt: bpy.props.BoolProperty(
            name='Alt',
            description='一键切换快捷键是否需要 Alt',
            default=False,
            update=_refresh_toggle_shortcut_keymap,
        )

        toggle_shortcut_restore_workspace: bpy.props.BoolProperty(
            name='退出时返回原工作区',
            description='通过一键快捷键退出 SU Mode 时，尝试返回进入前的 Blender 工作区',
            default=True,
        )

        def draw(self, context):
            layout = self.layout
            layout.label(text='SU Modeling Mode 设置')
            box = layout.box()
            box.label(text='单位输入')
            box.prop(self, 'default_input_unit')
            box.operator('su_mode.apply_unit_settings', text='应用单位到当前场景', icon='SCENE_DATA')

            box = layout.box()
            box.label(text='SU 工作区')
            box.prop(self, 'auto_restore_workspace')
            box.prop(self, 'auto_switch_workspace_on_startup')
            box.prop(self, 'show_su_wire_overlay')
            box.prop(self, 'auto_disable_wire_overlay_on_complex_scene')
            box.prop(self, 'hide_su_floor_grid_by_default')
            box.prop(self, 'show_su_xyz_axes')
            box.prop(self, 'wire_opacity')
            box.prop(self, 'show_su_cavity')

            box = layout.box()
            box.label(text='一键进入 / 退出')
            box.prop(self, 'toggle_shortcut_enabled')
            row = box.row(align=True)
            row.prop(self, 'toggle_shortcut_ctrl', toggle=True)
            row.prop(self, 'toggle_shortcut_shift', toggle=True)
            row.prop(self, 'toggle_shortcut_alt', toggle=True)
            box.prop(self, 'toggle_shortcut_key')
            box.prop(self, 'toggle_shortcut_restore_workspace')
            try:
                box.operator('su_mode.refresh_toggle_shortcut_keymap', text='应用一键切换快捷键', icon='FILE_REFRESH')
            except Exception:
                pass


    class SU_OT_apply_unit_settings(bpy.types.Operator):
        bl_idname = 'su_mode.apply_unit_settings'
        bl_label = '应用 SU 单位设置'
        bl_description = '把插件默认输入单位同步到当前 Blender 场景单位'
        bl_options = {'REGISTER'}

        def execute(self, context):
            if apply_unit_settings_to_scene(context):
                self.report({'INFO'}, '已应用 SU 单位设置到当前场景')
                return {'FINISHED'}
            self.report({'ERROR'}, '应用单位设置失败')
            return {'CANCELLED'}


    _CLASSES = (SUModelingPreferences, SU_OT_apply_unit_settings)
else:
    _CLASSES = ()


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
