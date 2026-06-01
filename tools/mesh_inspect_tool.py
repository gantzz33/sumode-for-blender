
# su_modeling_mode/tools/mesh_inspect_tool.py
# -*- coding: utf-8 -*-
"""
SU Mesh Inspect Tool V1

用途：
- 检查 Mesh 模型的基础拓扑状态；
- 辅助判断为什么不能封面、不能推拉、不能形成实体；
- 服务于当前 SU Modeling Mode 的建模流程：
  曲线转 Mesh → 网格清理 → 封面 → 推拉 → 模型检查。

检查内容：
1. 顶点 / 边 / 面数量；
2. 孤立点；
3. 无面边；
4. 边界边；
5. 非流形边；
6. 多面共边；
7. 退化边；
8. 退化面；
9. 疑似重复点；
10. 法线方向简单统计；
11. 是否可能是封闭体；
12. 可选在编辑模式中高亮问题元素。

说明：
- 本工具不修改模型，除非开启“选中问题元素”；
- 检查结果会打印到控制台，并通过 report 显示摘要；
- 后续 V2 可增加可视化 overlay、问题列表面板、自动修复建议。
"""

import bpy
import bmesh
from mathutils import Vector
from bpy.props import (
    BoolProperty,
    FloatProperty,
    EnumProperty,
)


class SUMeshInspectTool(bpy.types.Operator):
    bl_idname = "su_mode.mesh_inspect_tool"
    bl_label = "SU Mesh Inspect Tool"
    bl_description = "检查 Mesh 拓扑问题"
    bl_options = {'REGISTER', 'UNDO'}

    duplicate_threshold_mm: FloatProperty(
        name="重复点阈值 mm",
        description="距离小于该值的顶点会被统计为疑似重复点",
        default=1.0,
        min=0.0,
        max=100000.0,
    )

    degenerate_edge_threshold_mm: FloatProperty(
        name="退化边阈值 mm",
        description="长度小于该值的边统计为退化边",
        default=0.1,
        min=0.0,
        max=100000.0,
    )

    select_problem_elements: BoolProperty(
        name="选中问题元素",
        description="检查后进入编辑模式并选中问题元素",
        default=False,
    )

    problem_select_mode: EnumProperty(
        name="选中类型",
        description="选择要高亮的问题类型",
        items=[
            ("BOUNDARY", "边界/无面边", "选中边界边和无面边"),
            ("NON_MANIFOLD", "非流形边", "选中非流形边"),
            ("LOOSE", "孤立点", "选中孤立点"),
            ("DEGENERATE", "退化元素", "选中退化边和退化面相关元素"),
            ("ALL", "全部问题", "选中所有可识别问题元素"),
        ],
        default="ALL",
    )

    print_details: BoolProperty(
        name="打印详细结果",
        description="在系统控制台打印每个对象的详细检查报告",
        default=True,
    )

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _duplicate_threshold(self):
        return max(0.0, float(self.duplicate_threshold_mm) / 1000.0)

    def _degenerate_edge_threshold(self):
        return max(0.0, float(self.degenerate_edge_threshold_mm) / 1000.0)

    def _selected_mesh_objects(self, context):
        return [
            obj for obj in context.selected_objects
            if obj and obj.type == "MESH"
        ]

    def _world_bbox_center(self, obj):
        if not obj or obj.type != "MESH" or not obj.data.vertices:
            return Vector((0, 0, 0))

        mw = obj.matrix_world
        pts = [mw @ v.co for v in obj.data.vertices]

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
    # Inspect
    # ------------------------------------------------------------------

    def _count_duplicate_like_verts(self, bm):
        threshold = self._duplicate_threshold()
        if threshold <= 0 or len(bm.verts) < 2:
            return 0

        # 简单空间哈希，避免 O(n^2)
        cell = threshold
        buckets = {}
        dup_count = 0

        def key_for(co):
            return (
                int(co.x // cell),
                int(co.y // cell),
                int(co.z // cell),
            )

        for v in bm.verts:
            key = key_for(v.co)
            found = False

            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for dz in (-1, 0, 1):
                        k = (key[0] + dx, key[1] + dy, key[2] + dz)
                        for other in buckets.get(k, []):
                            if (v.co - other.co).length <= threshold:
                                found = True
                                break
                        if found:
                            break
                    if found:
                        break
                if found:
                    break

            if found:
                dup_count += 1

            buckets.setdefault(key, []).append(v)

        return dup_count

    def _inspect_bmesh(self, bm):
        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        bm.faces.ensure_lookup_table()

        threshold = self._degenerate_edge_threshold()

        loose_verts = [v for v in bm.verts if len(v.link_edges) == 0 and len(v.link_faces) == 0]
        no_face_edges = [e for e in bm.edges if len(e.link_faces) == 0]
        boundary_edges = [e for e in bm.edges if len(e.link_faces) == 1]
        non_manifold_edges = [e for e in bm.edges if not e.is_manifold]
        multi_face_edges = [e for e in bm.edges if len(e.link_faces) > 2]

        degenerate_edges = []
        if threshold > 0:
            degenerate_edges = [
                e for e in bm.edges
                if (e.verts[0].co - e.verts[1].co).length <= threshold
            ]

        degenerate_faces = []
        for f in bm.faces:
            try:
                if f.calc_area() <= 1e-12:
                    degenerate_faces.append(f)
            except Exception:
                pass

        duplicate_like = self._count_duplicate_like_verts(bm)

        normal_up = 0
        normal_down = 0
        normal_side = 0

        for f in bm.faces:
            nz = f.normal.z
            if nz > 0.5:
                normal_up += 1
            elif nz < -0.5:
                normal_down += 1
            else:
                normal_side += 1

        possible_closed_solid = (
            len(bm.faces) > 0
            and len(boundary_edges) == 0
            and len(no_face_edges) == 0
            and len(non_manifold_edges) == 0
        )

        return {
            "verts": len(bm.verts),
            "edges": len(bm.edges),
            "faces": len(bm.faces),
            "loose_verts": loose_verts,
            "no_face_edges": no_face_edges,
            "boundary_edges": boundary_edges,
            "non_manifold_edges": non_manifold_edges,
            "multi_face_edges": multi_face_edges,
            "degenerate_edges": degenerate_edges,
            "degenerate_faces": degenerate_faces,
            "duplicate_like": duplicate_like,
            "normal_up": normal_up,
            "normal_down": normal_down,
            "normal_side": normal_side,
            "possible_closed_solid": possible_closed_solid,
        }

    def _inspect_object(self, obj):
        bm = bmesh.new()
        bm.from_mesh(obj.data)

        try:
            result = self._inspect_bmesh(bm)
            return result

        finally:
            bm.free()

    # ------------------------------------------------------------------
    # Select problem elements
    # ------------------------------------------------------------------

    def _select_problem_elements_in_object(self, context, obj):
        """
        进入编辑模式并选中问题元素。
        只对单个 active 对象执行。
        """
        if not obj or obj.type != "MESH":
            return False

        try:
            bpy.ops.object.mode_set(mode='OBJECT')
        except Exception:
            pass

        bpy.ops.object.select_all(action='DESELECT')
        obj.select_set(True)
        context.view_layer.objects.active = obj

        bpy.ops.object.mode_set(mode='EDIT')
        bm = bmesh.from_edit_mesh(obj.data)

        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        bm.faces.ensure_lookup_table()

        for v in bm.verts:
            v.select = False
        for e in bm.edges:
            e.select = False
        for f in bm.faces:
            f.select = False

        threshold = self._degenerate_edge_threshold()

        select_vertices = []
        select_edges = []
        select_faces = []

        if self.problem_select_mode in {"LOOSE", "ALL"}:
            select_vertices.extend([
                v for v in bm.verts
                if len(v.link_edges) == 0 and len(v.link_faces) == 0
            ])

        if self.problem_select_mode in {"BOUNDARY", "ALL"}:
            select_edges.extend([
                e for e in bm.edges
                if len(e.link_faces) <= 1
            ])

        if self.problem_select_mode in {"NON_MANIFOLD", "ALL"}:
            select_edges.extend([
                e for e in bm.edges
                if not e.is_manifold
            ])

        if self.problem_select_mode in {"DEGENERATE", "ALL"}:
            if threshold > 0:
                select_edges.extend([
                    e for e in bm.edges
                    if (e.verts[0].co - e.verts[1].co).length <= threshold
                ])

            for f in bm.faces:
                try:
                    if f.calc_area() <= 1e-12:
                        select_faces.append(f)
                except Exception:
                    pass

        for v in set(select_vertices):
            v.select = True

        for e in set(select_edges):
            e.select = True
            for v in e.verts:
                v.select = True

        for f in set(select_faces):
            f.select = True
            for e in f.edges:
                e.select = True
            for v in f.verts:
                v.select = True

        bmesh.update_edit_mesh(obj.data, loop_triangles=False, destructive=False)

        # 根据问题类型设置选择模式
        try:
            if select_faces:
                bpy.ops.mesh.select_mode(type="FACE")
            elif select_edges:
                bpy.ops.mesh.select_mode(type="EDGE")
            else:
                bpy.ops.mesh.select_mode(type="VERT")
        except Exception:
            pass

        return True

    # ------------------------------------------------------------------
    # Reporting
    # ------------------------------------------------------------------

    def _print_report_for_object(self, obj, result):
        if not self.print_details:
            return

        print("=" * 72)
        print(f"[SU MeshInspect] Object: {obj.name}")
        print(f"  Vertices: {result['verts']}")
        print(f"  Edges:    {result['edges']}")
        print(f"  Faces:    {result['faces']}")
        print("-" * 72)
        print(f"  Loose verts:         {len(result['loose_verts'])}")
        print(f"  No-face edges:       {len(result['no_face_edges'])}")
        print(f"  Boundary edges:      {len(result['boundary_edges'])}")
        print(f"  Non-manifold edges:  {len(result['non_manifold_edges'])}")
        print(f"  Multi-face edges:    {len(result['multi_face_edges'])}")
        print(f"  Degenerate edges:    {len(result['degenerate_edges'])}")
        print(f"  Degenerate faces:    {len(result['degenerate_faces'])}")
        print(f"  Duplicate-like verts:{result['duplicate_like']}")
        print("-" * 72)
        print(f"  Normals up:   {result['normal_up']}")
        print(f"  Normals down: {result['normal_down']}")
        print(f"  Normals side: {result['normal_side']}")
        print(f"  Possible closed solid: {result['possible_closed_solid']}")
        print("=" * 72)

    def _summary_message(self, results):
        total_objects = len(results)
        total_boundary = sum(len(r["boundary_edges"]) for r in results)
        total_nonmanifold = sum(len(r["non_manifold_edges"]) for r in results)
        total_loose = sum(len(r["loose_verts"]) for r in results)
        total_no_face = sum(len(r["no_face_edges"]) for r in results)
        total_degenerate = sum(len(r["degenerate_edges"]) + len(r["degenerate_faces"]) for r in results)

        return (
            f"检查 {total_objects} 个对象 | "
            f"边界边 {total_boundary} | "
            f"无面边 {total_no_face} | "
            f"非流形边 {total_nonmanifold} | "
            f"孤立点 {total_loose} | "
            f"退化元素 {total_degenerate}"
        )

    # ------------------------------------------------------------------
    # Execute / UI
    # ------------------------------------------------------------------

    def execute(self, context):
        objs = self._selected_mesh_objects(context)

        if not objs:
            self.report({'WARNING'}, "请先选择至少一个 Mesh 对象")
            return {'CANCELLED'}

        try:
            if context.active_object and context.active_object.mode != "OBJECT":
                bpy.ops.object.mode_set(mode='OBJECT')
        except Exception:
            pass

        results = []

        for obj in objs:
            result = self._inspect_object(obj)
            results.append(result)
            self._print_report_for_object(obj, result)

        if self.select_problem_elements and objs:
            # 只高亮 active 或第一个对象，避免多对象编辑模式复杂化。
            active = context.active_object if context.active_object in objs else objs[0]
            self._select_problem_elements_in_object(context, active)

        msg = self._summary_message(results)
        self.report({'INFO'}, msg)
        print(f"[SU MeshInspect] {msg}")

        return {'FINISHED'}

    def invoke(self, context, event):
        objs = self._selected_mesh_objects(context)

        if not objs:
            self.report({'WARNING'}, "请先选择至少一个 Mesh 对象")
            return {'CANCELLED'}

        return context.window_manager.invoke_props_dialog(self, width=460)

    def draw(self, context):
        layout = self.layout

        layout.label(text="SU 模型检查工具")

        threshold_box = layout.box()
        threshold_box.label(text="阈值")
        threshold_box.prop(self, "duplicate_threshold_mm")
        threshold_box.prop(self, "degenerate_edge_threshold_mm")

        layout.separator()

        select_box = layout.box()
        select_box.label(text="问题高亮")
        select_box.prop(self, "select_problem_elements")
        if self.select_problem_elements:
            select_box.prop(self, "problem_select_mode")

        layout.separator()

        layout.prop(self, "print_details")

        layout.separator()
        layout.label(text="详细结果会打印到系统控制台。")


def register():
    bpy.utils.register_class(SUMeshInspectTool)


def unregister():
    bpy.utils.unregister_class(SUMeshInspectTool)
