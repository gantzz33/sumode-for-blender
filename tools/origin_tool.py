
# su_modeling_mode/tools/origin_tool.py
# -*- coding: utf-8 -*-
"""
SU Origin Tool V1

用途：
- 把选中对象的质点 Origin 移动到几何中心；
- 保持模型在场景中的视觉位置不变；
- 支持 Mesh / Curve；
- 支持多选批量处理。

为什么需要：
- 我们的 SU 工具在创建对象时，有些对象的数据点可能直接使用世界坐标；
- 这样对象 Origin 可能不在模型中心；
- 这会影响后续移动、旋转、缩放、阵列、复制等操作；
- 本工具可以作为通用修复工具，也可以为后续其他工具复用逻辑。

中心模式：
1. BOUNDS：
   - 使用世界包围盒中心；
   - 更符合 Blender “Origin to Geometry” 常用效果；
   - 默认使用。

2. AVERAGE：
   - 使用所有顶点 / 控制点的平均中心；
   - 对非对称分布可能更接近数学重心；
   - 但不等同真实面积/体积质心。

支持对象：
- Mesh
- Curve，包括 Bezier / Poly / NURBS

注意：
- 本工具只移动 Origin；
- 不会改变模型视觉位置；
- 不会修改拓扑；
- 不会应用旋转/缩放。
"""

import bpy
from mathutils import Vector
from bpy.props import EnumProperty, BoolProperty


class SUOriginTool(bpy.types.Operator):
    bl_idname = "su_mode.origin_tool"
    bl_label = "SU Origin To Geometry"
    bl_description = "把选中对象的质点移动到几何中心，保持视觉位置不变"
    bl_options = {'REGISTER', 'UNDO'}

    center_mode: EnumProperty(
        name="中心方式",
        description="计算质点目标位置的方式",
        items=[
            ("BOUNDS", "包围盒中心", "使用世界坐标包围盒中心"),
            ("AVERAGE", "点平均中心", "使用所有顶点/控制点的平均位置"),
        ],
        default="BOUNDS",
    )

    include_curve_handles: BoolProperty(
        name="Curve 包含手柄",
        description="计算 Curve 中心时是否包含 Bezier 手柄。关闭则只使用锚点。",
        default=True,
    )

    select_result: BoolProperty(
        name="保持选中",
        description="完成后保持处理过的对象处于选中状态",
        default=True,
    )

    # ------------------------------------------------------------------
    # Selection
    # ------------------------------------------------------------------

    def _selected_supported_objects(self, context):
        return [
            obj for obj in context.selected_objects
            if obj and obj.type in {"MESH", "CURVE"}
        ]

    # ------------------------------------------------------------------
    # Point extraction
    # ------------------------------------------------------------------

    def _mesh_world_points(self, obj):
        if not obj or obj.type != "MESH":
            return []

        mw = obj.matrix_world
        pts = []

        try:
            for v in obj.data.vertices:
                pts.append(mw @ v.co)
        except Exception:
            pass

        return pts

    def _curve_world_points(self, obj):
        if not obj or obj.type != "CURVE":
            return []

        mw = obj.matrix_world
        pts = []

        try:
            for spline in obj.data.splines:
                if spline.type == 'BEZIER':
                    for bp in spline.bezier_points:
                        pts.append(mw @ bp.co)

                        if self.include_curve_handles:
                            pts.append(mw @ bp.handle_left)
                            pts.append(mw @ bp.handle_right)

                elif spline.type in {'POLY', 'NURBS'}:
                    for p in spline.points:
                        pts.append(mw @ Vector((p.co.x, p.co.y, p.co.z)))
        except Exception:
            pass

        return pts

    def _object_world_points(self, obj):
        if obj.type == "MESH":
            return self._mesh_world_points(obj)
        if obj.type == "CURVE":
            return self._curve_world_points(obj)
        return []

    # ------------------------------------------------------------------
    # Center calculation
    # ------------------------------------------------------------------

    def _center_from_points(self, pts):
        if not pts:
            return None

        if self.center_mode == "AVERAGE":
            total = Vector((0.0, 0.0, 0.0))
            for p in pts:
                total += p
            return total / len(pts)

        # BOUNDS
        min_v = Vector((
            min(p.x for p in pts),
            min(p.y for p in pts),
            min(p.z for p in pts),
        ))
        max_v = Vector((
            max(p.x for p in pts),
            max(p.y for p in pts),
            max(p.z for p in pts),
        ))

        return (min_v + max_v) * 0.5

    # ------------------------------------------------------------------
    # Origin moving
    # ------------------------------------------------------------------

    def _move_mesh_origin_keep_world(self, obj, center_world):
        """
        移动 Mesh Origin 到 center_world，保持视觉位置不变。
        """
        if not obj or obj.type != "MESH":
            return False

        old_mw = obj.matrix_world.copy()
        new_mw = old_mw.copy()
        new_mw.translation = center_world
        inv_new = new_mw.inverted()

        try:
            for v in obj.data.vertices:
                world = old_mw @ v.co
                v.co = inv_new @ world

            obj.matrix_world = new_mw
            obj.data.update()

            return True

        except Exception as e:
            print(f"[SU Origin] mesh origin failed {obj.name}: {e}")
            return False

    def _move_curve_origin_keep_world(self, obj, center_world):
        """
        移动 Curve Origin 到 center_world，保持视觉位置不变。
        """
        if not obj or obj.type != "CURVE":
            return False

        old_mw = obj.matrix_world.copy()
        new_mw = old_mw.copy()
        new_mw.translation = center_world
        inv_new = new_mw.inverted()

        try:
            for spline in obj.data.splines:
                if spline.type == 'BEZIER':
                    for bp in spline.bezier_points:
                        bp.co = inv_new @ (old_mw @ bp.co)
                        bp.handle_left = inv_new @ (old_mw @ bp.handle_left)
                        bp.handle_right = inv_new @ (old_mw @ bp.handle_right)

                elif spline.type in {'POLY', 'NURBS'}:
                    for p in spline.points:
                        world = old_mw @ Vector((p.co.x, p.co.y, p.co.z))
                        local = inv_new @ world
                        p.co = (local.x, local.y, local.z, p.co.w)

            obj.matrix_world = new_mw
            obj.data.update_tag()

            return True

        except Exception as e:
            print(f"[SU Origin] curve origin failed {obj.name}: {e}")
            return False

    def _center_origin_for_object(self, obj):
        pts = self._object_world_points(obj)

        if not pts:
            print(f"[SU Origin] no geometry points: {obj.name}")
            return False

        center_world = self._center_from_points(pts)

        if center_world is None:
            return False

        if obj.type == "MESH":
            ok = self._move_mesh_origin_keep_world(obj, center_world)
        elif obj.type == "CURVE":
            ok = self._move_curve_origin_keep_world(obj, center_world)
        else:
            ok = False

        if ok:
            print(f"[SU Origin] centered origin: {obj.name} -> {tuple(center_world)}")

        return ok

    # ------------------------------------------------------------------
    # Execute / UI
    # ------------------------------------------------------------------

    def execute(self, context):
        objs = self._selected_supported_objects(context)

        if not objs:
            self.report({'WARNING'}, "请先选择 Mesh 或 Curve 对象")
            return {'CANCELLED'}

        processed = []

        for obj in objs:
            if self._center_origin_for_object(obj):
                processed.append(obj)

        if self.select_result:
            try:
                bpy.ops.object.select_all(action='DESELECT')
                for obj in processed:
                    if obj.name in bpy.data.objects:
                        obj.select_set(True)
                if processed:
                    context.view_layer.objects.active = processed[0]
            except Exception:
                pass

        if not processed:
            self.report({'ERROR'}, "没有对象成功移动质点")
            return {'CANCELLED'}

        self.report({'INFO'}, f"已处理 {len(processed)} 个对象")
        return {'FINISHED'}

    def invoke(self, context, event):
        objs = self._selected_supported_objects(context)

        if not objs:
            self.report({'WARNING'}, "请先选择 Mesh 或 Curve 对象")
            return {'CANCELLED'}

        return context.window_manager.invoke_props_dialog(self, width=420)

    def draw(self, context):
        layout = self.layout

        layout.label(text="SU 质点居中工具")

        col = layout.column(align=True)
        col.prop(self, "center_mode")
        col.prop(self, "select_result")

        layout.separator()

        curve_box = layout.box()
        curve_box.label(text="Curve 设置")
        curve_box.prop(self, "include_curve_handles")

        layout.separator()

        if self.center_mode == "BOUNDS":
            layout.label(text="当前：使用包围盒中心")
        else:
            layout.label(text="当前：使用点平均中心")

        layout.label(text="模型视觉位置会保持不变。")


def register():
    bpy.utils.register_class(SUOriginTool)


def unregister():
    bpy.utils.unregister_class(SUOriginTool)
