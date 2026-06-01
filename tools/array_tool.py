
# su_modeling_mode/tools/array_tool.py
# -*- coding: utf-8 -*-
"""
SU Array Tool

目标：
- 不手写阵列复制；
- 封装 Blender 原生 Array Modifier；
- 提供更接近 SU 工作流的简化入口。

功能：
1. 对选中的 Mesh 对象添加 Array Modifier；
2. 支持 X / Y / Z 方向；
3. 支持固定间距 mm；
4. 支持相对偏移；
5. 支持合并顶点；
6. 可选立即应用修改器；
7. 支持多对象同时添加阵列；
8. 不影响现有选择 / 移动 / 推拉 / 偏移工具。

建议用法：
- 建模阶段建议不勾选“立即应用修改器”，保持非破坏式；
- 需要进一步编辑阵列结果时，再手动应用修改器或勾选立即应用。
"""

import bpy
from bpy.props import (
    IntProperty,
    FloatProperty,
    EnumProperty,
    BoolProperty,
)


class SUArrayTool(bpy.types.Operator):
    bl_idname = "su_mode.array_tool"
    bl_label = "SU Array Tool"
    bl_description = "给选中对象添加 Blender Array Modifier"
    bl_options = {'REGISTER', 'UNDO'}

    count: IntProperty(
        name="数量",
        description="阵列总数量，包含原始对象",
        default=3,
        min=1,
        max=1000,
    )

    axis: EnumProperty(
        name="方向",
        description="阵列方向",
        items=[
            ("X", "X 红轴", "沿 X 方向阵列"),
            ("Y", "Y 绿轴", "沿 Y 方向阵列"),
            ("Z", "Z 蓝轴", "沿 Z 方向阵列"),
            ("CUSTOM", "自定义 XYZ", "使用下方自定义 XYZ 距离"),
        ],
        default="X",
    )

    distance_mm: FloatProperty(
        name="间距 mm",
        description="固定偏移距离，单位毫米",
        default=1000.0,
        min=-1000000.0,
        max=1000000.0,
    )

    custom_x_mm: FloatProperty(
        name="自定义 X mm",
        description="自定义 X 方向间距",
        default=1000.0,
        min=-1000000.0,
        max=1000000.0,
    )

    custom_y_mm: FloatProperty(
        name="自定义 Y mm",
        description="自定义 Y 方向间距",
        default=0.0,
        min=-1000000.0,
        max=1000000.0,
    )

    custom_z_mm: FloatProperty(
        name="自定义 Z mm",
        description="自定义 Z 方向间距",
        default=0.0,
        min=-1000000.0,
        max=1000000.0,
    )

    use_relative_offset: BoolProperty(
        name="使用相对偏移",
        description="使用对象尺寸作为偏移单位；关闭则使用固定 mm 间距",
        default=False,
    )

    relative_factor: FloatProperty(
        name="相对偏移倍数",
        description="使用相对偏移时的倍数，1.0 表示一个对象自身尺寸",
        default=1.0,
        min=-1000.0,
        max=1000.0,
    )

    use_merge_vertices: BoolProperty(
        name="合并顶点",
        description="启用 Array Modifier 的 Merge Vertices，适合首尾相接的线性阵列",
        default=False,
    )

    merge_threshold_mm: FloatProperty(
        name="合并距离 mm",
        description="合并顶点距离，单位毫米",
        default=1.0,
        min=0.0,
        max=100000.0,
    )

    apply_modifier: BoolProperty(
        name="立即应用修改器",
        description="立即把 Array Modifier 应用成真实几何；不建议默认开启",
        default=False,
    )

    def _selected_mesh_objects(self, context):
        return [obj for obj in context.selected_objects if obj and obj.type == "MESH"]

    def _constant_offset_vector(self):
        distance_m = self.distance_mm / 1000.0

        if self.axis == "X":
            return (distance_m, 0.0, 0.0)
        if self.axis == "Y":
            return (0.0, distance_m, 0.0)
        if self.axis == "Z":
            return (0.0, 0.0, distance_m)

        return (
            self.custom_x_mm / 1000.0,
            self.custom_y_mm / 1000.0,
            self.custom_z_mm / 1000.0,
        )

    def _relative_offset_vector(self):
        factor = self.relative_factor

        if self.axis == "X":
            return (factor, 0.0, 0.0)
        if self.axis == "Y":
            return (0.0, factor, 0.0)
        if self.axis == "Z":
            return (0.0, 0.0, factor)

        # 自定义相对偏移时，把自定义 mm 当作方向向量归一化近似处理
        x = self.custom_x_mm
        y = self.custom_y_mm
        z = self.custom_z_mm
        length = (x * x + y * y + z * z) ** 0.5

        if length < 1e-9:
            return (factor, 0.0, 0.0)

        return (
            factor * x / length,
            factor * y / length,
            factor * z / length,
        )

    def _make_unique_modifier_name(self, obj):
        base = "SU_Array"
        existing = {m.name for m in obj.modifiers}

        if base not in existing:
            return base

        index = 1
        while True:
            name = f"{base}_{index:02d}"
            if name not in existing:
                return name
            index += 1

    def _configure_modifier(self, mod):
        mod.count = int(self.count)

        mod.use_relative_offset = bool(self.use_relative_offset)
        mod.use_constant_offset = not bool(self.use_relative_offset)

        if self.use_relative_offset:
            mod.relative_offset_displace = self._relative_offset_vector()
            mod.constant_offset_displace = (0.0, 0.0, 0.0)
        else:
            mod.relative_offset_displace = (0.0, 0.0, 0.0)
            mod.constant_offset_displace = self._constant_offset_vector()

        mod.use_merge_vertices = bool(self.use_merge_vertices)
        mod.use_merge_vertices_cap = bool(self.use_merge_vertices)
        mod.merge_threshold = self.merge_threshold_mm / 1000.0

    def execute(self, context):
        objs = self._selected_mesh_objects(context)

        if not objs:
            self.report({'WARNING'}, "请先选择至少一个 Mesh 对象")
            return {'CANCELLED'}

        created = []

        active_before = context.view_layer.objects.active

        for obj in objs:
            try:
                mod_name = self._make_unique_modifier_name(obj)
                mod = obj.modifiers.new(mod_name, 'ARRAY')
                self._configure_modifier(mod)
                created.append((obj, mod.name))
            except Exception as e:
                print(f"[SU Array] failed on {obj.name}: {e}")

        if not created:
            self.report({'ERROR'}, "阵列修改器创建失败")
            return {'CANCELLED'}

        if self.apply_modifier:
            for obj, mod_name in created:
                try:
                    bpy.ops.object.mode_set(mode='OBJECT')
                except Exception:
                    pass

                try:
                    bpy.ops.object.select_all(action='DESELECT')
                    obj.select_set(True)
                    context.view_layer.objects.active = obj
                    bpy.ops.object.modifier_apply(modifier=mod_name)
                except Exception as e:
                    print(f"[SU Array] apply failed on {obj.name}/{mod_name}: {e}")

            # 恢复选择
            try:
                bpy.ops.object.select_all(action='DESELECT')
                for obj, _ in created:
                    if obj.name in bpy.data.objects:
                        obj.select_set(True)
                if active_before and active_before.name in bpy.data.objects:
                    context.view_layer.objects.active = active_before
            except Exception:
                pass

        self.report(
            {'INFO'},
            f"已为 {len(created)} 个对象添加阵列"
        )

        print(f"[SU Array] added array modifier to {len(created)} objects")
        return {'FINISHED'}

    def invoke(self, context, event):
        objs = self._selected_mesh_objects(context)

        if not objs:
            self.report({'WARNING'}, "请先选择至少一个 Mesh 对象")
            return {'CANCELLED'}

        return context.window_manager.invoke_props_dialog(self, width=420)

    def draw(self, context):
        layout = self.layout

        layout.label(text="SU 阵列工具")

        col = layout.column(align=True)
        col.prop(self, "count")
        col.prop(self, "axis")

        if self.axis == "CUSTOM":
            box = layout.box()
            box.label(text="自定义固定距离")
            box.prop(self, "custom_x_mm")
            box.prop(self, "custom_y_mm")
            box.prop(self, "custom_z_mm")
        else:
            col.prop(self, "distance_mm")

        layout.separator()

        box = layout.box()
        box.prop(self, "use_relative_offset")

        if self.use_relative_offset:
            box.prop(self, "relative_factor")
            box.label(text="相对偏移会根据对象尺寸计算间距")
        else:
            box.label(text="固定偏移使用 mm 间距")

        layout.separator()

        merge_box = layout.box()
        merge_box.prop(self, "use_merge_vertices")
        if self.use_merge_vertices:
            merge_box.prop(self, "merge_threshold_mm")

        layout.separator()
        layout.prop(self, "apply_modifier")


def register():
    bpy.utils.register_class(SUArrayTool)


def unregister():
    bpy.utils.unregister_class(SUArrayTool)
