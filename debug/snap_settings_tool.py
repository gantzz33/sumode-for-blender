
# su_modeling_mode/tools/snap_settings_tool.py
# -*- coding: utf-8 -*-
"""
SU Snap Settings Tool V1

统一吸附设置工具。

用途：
- 管理 core.snap_engine 的全局设置；
- 让后续吸附工具可以统一读取 WindowManager 设置；
- 当前 snap_engine V2 已支持 from_context(context)。

说明：
- 已有吸附测试工具中如果直接 SUSnapEngine(pixel_radius=30) 创建，
  仍然会使用默认值；
- 后续正式合并工具时，会统一改为 make_default_snap_engine(context)；
- 本工具先提供统一设置入口，便于回归测试。
"""

import bpy
from bpy.props import (
    BoolProperty,
    FloatProperty,
)


SNAP_DEFAULTS = {
    "su_snap_pixel_radius": 28.0,
    "su_snap_use_vertices": True,
    "su_snap_use_edge_midpoints": True,
    "su_snap_use_edge_points": True,
    "su_snap_use_face_centers": True,
    "su_snap_use_object_origin": True,
    "su_snap_use_bounds_center": True,
    "su_snap_use_curve_points": True,
    "su_snap_use_curve_handles": False,
}


def ensure_snap_defaults(context):
    wm = context.window_manager

    for key, value in SNAP_DEFAULTS.items():
        try:
            if key not in wm:
                wm[key] = value
        except Exception:
            pass


class SUSnapSettingsTool(bpy.types.Operator):
    bl_idname = "su_mode.snap_settings_tool"
    bl_label = "SU Snap Settings"
    bl_description = "统一吸附系统设置"
    bl_options = {'REGISTER'}

    pixel_radius: FloatProperty(
        name="吸附半径 px",
        description="鼠标距离吸附点多少像素内触发吸附",
        default=28.0,
        min=2.0,
        max=120.0,
    )

    use_vertices: BoolProperty(
        name="顶点",
        description="吸附 Mesh 顶点",
        default=True,
    )

    use_edge_midpoints: BoolProperty(
        name="边中点",
        description="吸附 Mesh 边中点",
        default=True,
    )

    use_edge_points: BoolProperty(
        name="边上最近点",
        description="吸附到 Mesh 边上的最近点",
        default=True,
    )

    use_face_centers: BoolProperty(
        name="面中心",
        description="吸附 Mesh 面中心",
        default=True,
    )

    use_object_origin: BoolProperty(
        name="对象原点",
        description="吸附对象 Origin",
        default=True,
    )

    use_bounds_center: BoolProperty(
        name="包围盒中心",
        description="吸附对象包围盒中心",
        default=True,
    )

    use_curve_points: BoolProperty(
        name="Curve 锚点",
        description="吸附 Curve 锚点 / Poly 点",
        default=True,
    )

    use_curve_handles: BoolProperty(
        name="Curve 手柄",
        description="吸附 Bezier 手柄点；默认关闭，避免干扰",
        default=False,
    )

    def _load_from_wm(self, context):
        ensure_snap_defaults(context)
        wm = context.window_manager

        self.pixel_radius = float(wm.get("su_snap_pixel_radius", 28.0))
        self.use_vertices = bool(wm.get("su_snap_use_vertices", True))
        self.use_edge_midpoints = bool(wm.get("su_snap_use_edge_midpoints", True))
        self.use_edge_points = bool(wm.get("su_snap_use_edge_points", True))
        self.use_face_centers = bool(wm.get("su_snap_use_face_centers", True))
        self.use_object_origin = bool(wm.get("su_snap_use_object_origin", True))
        self.use_bounds_center = bool(wm.get("su_snap_use_bounds_center", True))
        self.use_curve_points = bool(wm.get("su_snap_use_curve_points", True))
        self.use_curve_handles = bool(wm.get("su_snap_use_curve_handles", False))

    def _save_to_wm(self, context):
        wm = context.window_manager

        wm["su_snap_pixel_radius"] = float(self.pixel_radius)
        wm["su_snap_use_vertices"] = bool(self.use_vertices)
        wm["su_snap_use_edge_midpoints"] = bool(self.use_edge_midpoints)
        wm["su_snap_use_edge_points"] = bool(self.use_edge_points)
        wm["su_snap_use_face_centers"] = bool(self.use_face_centers)
        wm["su_snap_use_object_origin"] = bool(self.use_object_origin)
        wm["su_snap_use_bounds_center"] = bool(self.use_bounds_center)
        wm["su_snap_use_curve_points"] = bool(self.use_curve_points)
        wm["su_snap_use_curve_handles"] = bool(self.use_curve_handles)

    def invoke(self, context, event):
        self._load_from_wm(context)
        return context.window_manager.invoke_props_dialog(self, width=460)

    def execute(self, context):
        self._save_to_wm(context)
        self.report({'INFO'}, "吸附设置已更新")
        print("[SU SnapSettings] updated")
        return {'FINISHED'}

    def draw(self, context):
        layout = self.layout

        layout.label(text="SU 吸附设置 V1")

        radius_box = layout.box()
        radius_box.label(text="范围")
        radius_box.prop(self, "pixel_radius")

        mesh_box = layout.box()
        mesh_box.label(text="Mesh 吸附")
        mesh_box.prop(self, "use_vertices")
        mesh_box.prop(self, "use_edge_midpoints")
        mesh_box.prop(self, "use_edge_points")
        mesh_box.prop(self, "use_face_centers")

        obj_box = layout.box()
        obj_box.label(text="对象吸附")
        obj_box.prop(self, "use_object_origin")
        obj_box.prop(self, "use_bounds_center")

        curve_box = layout.box()
        curve_box.label(text="Curve 吸附")
        curve_box.prop(self, "use_curve_points")
        curve_box.prop(self, "use_curve_handles")

        layout.separator()
        layout.label(text="提示：边上最近点吸附在 V21 已加入。")


def register():
    bpy.utils.register_class(SUSnapSettingsTool)


def unregister():
    bpy.utils.unregister_class(SUSnapSettingsTool)
