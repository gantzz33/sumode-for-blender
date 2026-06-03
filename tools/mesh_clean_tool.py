
# su_modeling_mode/tools/mesh_clean_tool.py
# -*- coding: utf-8 -*-
"""
SU Mesh Clean Tool V1

用途：
- 清理 Mesh 中的重复点、极短碎边、曲线转网格后的冗余点；
- 为“曲线转网格 → 封面 → 推拉”工作流做拓扑准备；
- 支持 Object Mode 多对象；
- 支持 Edit Mode 当前对象。

功能：
1. 删除重复点 remove_doubles；
2. 删除极短碎边；
3. 溶解共线中间点；
4. 删除孤立点；
5. 重算法线；
6. 支持只处理线框共线点，避免误伤已有面。

推荐用法：
- 曲线转 Mesh 后，先用本工具清理；
- 再使用封面工具；
- 再用推拉工具。

限制：
- V1 是安全清理工具，不做复杂拓扑重建；
- 面内复杂自交、洞嵌套、多 loop 布尔关系不在本工具处理范围内。
"""

import math
import bpy
import bmesh
from mathutils import Vector
from bpy.props import (
    BoolProperty,
    FloatProperty,
)


class SUMeshCleanTool(bpy.types.Operator):
    bl_idname = "su_mode.mesh_clean_tool"
    bl_label = "SU Mesh Clean Tool"
    bl_description = "清理重复点、短边、共线点并重算法线"
    bl_options = {'REGISTER', 'UNDO'}

    remove_doubles: BoolProperty(
        name="删除重复点",
        description="合并距离很近的顶点，修复缝隙和重合点",
        default=True,
    )

    merge_threshold_mm: FloatProperty(
        name="合并阈值 mm",
        description="删除重复点使用的距离阈值",
        default=1.0,
        min=0.0,
        max=100000.0,
    )

    delete_short_edges: BoolProperty(
        name="删除极短碎边",
        description="删除长度小于阈值的边",
        default=True,
    )

    short_edge_threshold_mm: FloatProperty(
        name="短边阈值 mm",
        description="长度小于该值的边会被删除",
        default=0.5,
        min=0.0,
        max=100000.0,
    )

    dissolve_collinear: BoolProperty(
        name="溶解共线点",
        description="溶解两条边之间几乎共线的中间点，减少曲线转网格后的冗余点",
        default=False,
    )

    collinear_angle_deg: FloatProperty(
        name="共线角度阈值 °",
        description="越大越容易溶解。建议 1° 到 5°。",
        default=2.0,
        min=0.0,
        max=30.0,
    )

    collinear_wire_only: BoolProperty(
        name="只处理线框共线点",
        description="开启后只溶解没有面的边线顶点，避免破坏已有面",
        default=True,
    )

    remove_loose_verts: BoolProperty(
        name="删除孤立点",
        description="删除没有连接任何边和面的孤立顶点",
        default=True,
    )

    recalc_normals: BoolProperty(
        name="重算法线",
        description="清理后重新计算面法线",
        default=True,
    )

    keep_selection: BoolProperty(
        name="保持选中对象",
        description="Object Mode 下清理完成后保持对象选中",
        default=True,
    )

    # ------------------------------------------------------------------
    # Thresholds
    # ------------------------------------------------------------------

    def _merge_threshold(self):
        return max(0.0, float(self.merge_threshold_mm) / 1000.0)

    def _short_edge_threshold(self):
        return max(0.0, float(self.short_edge_threshold_mm) / 1000.0)

    def _collinear_angle_threshold_rad(self):
        return math.radians(max(0.0, float(self.collinear_angle_deg)))

    # ------------------------------------------------------------------
    # Selection
    # ------------------------------------------------------------------

    def _selected_mesh_objects(self, context):
        return [
            obj for obj in context.selected_objects
            if obj and obj.type == "MESH"
        ]

    # ------------------------------------------------------------------
    # Clean helpers
    # ------------------------------------------------------------------

    def _remove_doubles(self, bm):
        if not self.remove_doubles:
            return 0

        dist = self._merge_threshold()
        if dist <= 0:
            return 0

        before = len(bm.verts)

        try:
            bmesh.ops.remove_doubles(
                bm,
                verts=list(bm.verts),
                dist=dist
            )
            bm.verts.ensure_lookup_table()
            after = len(bm.verts)
            return max(0, before - after)
        except Exception as e:
            print(f"[SU MeshClean] remove doubles failed: {e}")
            return 0

    def _delete_short_edges(self, bm):
        if not self.delete_short_edges:
            return 0

        threshold = self._short_edge_threshold()
        if threshold <= 0:
            return 0

        bm.edges.ensure_lookup_table()

        edges = [
            e for e in bm.edges
            if e.is_valid and (e.verts[0].co - e.verts[1].co).length <= threshold
        ]

        if not edges:
            return 0

        try:
            bmesh.ops.delete(
                bm,
                geom=edges,
                context='EDGES'
            )
            return len(edges)
        except Exception as e:
            print(f"[SU MeshClean] delete short edges failed: {e}")
            return 0

    def _remove_loose_verts(self, bm):
        if not self.remove_loose_verts:
            return 0

        bm.verts.ensure_lookup_table()

        verts = [
            v for v in bm.verts
            if v.is_valid and len(v.link_edges) == 0 and len(v.link_faces) == 0
        ]

        if not verts:
            return 0

        try:
            bmesh.ops.delete(
                bm,
                geom=verts,
                context='VERTS'
            )
            return len(verts)
        except Exception as e:
            print(f"[SU MeshClean] remove loose verts failed: {e}")
            return 0

    def _is_wire_vertex(self, v):
        if len(v.link_edges) == 0:
            return False

        for e in v.link_edges:
            if len(e.link_faces) > 0:
                return False

        return True

    def _is_collinear_vertex(self, v):
        if not v.is_valid:
            return False

        if len(v.link_edges) != 2:
            return False

        if self.collinear_wire_only and not self._is_wire_vertex(v):
            return False

        e1, e2 = v.link_edges[0], v.link_edges[1]

        other1 = e1.other_vert(v)
        other2 = e2.other_vert(v)

        if other1 is None or other2 is None:
            return False

        a = (other1.co - v.co)
        b = (other2.co - v.co)

        if a.length < 1e-12 or b.length < 1e-12:
            return False

        a.normalize()
        b.normalize()

        # 共线中间点的两方向夹角接近 180°
        angle = a.angle(b, math.pi)
        diff = abs(math.pi - angle)

        return diff <= self._collinear_angle_threshold_rad()

    def _dissolve_collinear_verts(self, bm):
        if not self.dissolve_collinear:
            return 0

        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()

        candidates = [v for v in bm.verts if self._is_collinear_vertex(v)]

        if not candidates:
            return 0

        try:
            bmesh.ops.dissolve_verts(
                bm,
                verts=candidates,
                use_face_split=False,
                use_boundary_tear=False
            )
            return len(candidates)
        except Exception as e:
            print(f"[SU MeshClean] dissolve collinear failed: {e}")
            return 0

    def _recalc_normals(self, bm):
        if not self.recalc_normals:
            return False

        try:
            bm.normal_update()
            bmesh.ops.recalc_face_normals(
                bm,
                faces=list(bm.faces)
            )
            return True
        except Exception as e:
            print(f"[SU MeshClean] recalc normals failed: {e}")
            return False

    def _clean_bmesh(self, bm):
        """
        返回统计字典。
        """
        stats = {
            "removed_doubles": 0,
            "deleted_short_edges": 0,
            "dissolved_collinear": 0,
            "removed_loose_verts": 0,
            "normals_recalc": False,
        }

        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        bm.faces.ensure_lookup_table()

        # 先删除短边，再删除孤立点，再合并。
        stats["deleted_short_edges"] += self._delete_short_edges(bm)

        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        bm.faces.ensure_lookup_table()

        stats["removed_loose_verts"] += self._remove_loose_verts(bm)

        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        bm.faces.ensure_lookup_table()

        stats["removed_doubles"] += self._remove_doubles(bm)

        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        bm.faces.ensure_lookup_table()

        stats["dissolved_collinear"] += self._dissolve_collinear_verts(bm)

        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        bm.faces.ensure_lookup_table()

        stats["removed_loose_verts"] += self._remove_loose_verts(bm)

        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        bm.faces.ensure_lookup_table()

        stats["normals_recalc"] = self._recalc_normals(bm)

        return stats

    # ------------------------------------------------------------------
    # Object mode
    # ------------------------------------------------------------------

    def _clean_object_mode_obj(self, obj):
        if not obj or obj.type != "MESH":
            return None

        bm = bmesh.new()
        bm.from_mesh(obj.data)

        try:
            stats = self._clean_bmesh(bm)
            bm.to_mesh(obj.data)
            obj.data.update()
            return stats

        except Exception as e:
            print(f"[SU MeshClean] object clean failed {obj.name}: {e}")
            return None

        finally:
            bm.free()

    # ------------------------------------------------------------------
    # Edit mode
    # ------------------------------------------------------------------

    def _clean_edit_mode_active(self, context):
        obj = context.active_object

        if not obj or obj.type != "MESH" or obj.mode != "EDIT":
            return None

        bm = bmesh.from_edit_mesh(obj.data)

        try:
            stats = self._clean_bmesh(bm)
            bmesh.update_edit_mesh(obj.data, loop_triangles=False, destructive=True)
            return stats

        except Exception as e:
            print(f"[SU MeshClean] edit clean failed {obj.name}: {e}")
            return None

    # ------------------------------------------------------------------
    # Stats
    # ------------------------------------------------------------------

    def _merge_stats(self, total, item):
        if not item:
            return total

        for key, value in item.items():
            if isinstance(value, bool):
                total[key] = total.get(key, False) or value
            else:
                total[key] = total.get(key, 0) + value

        return total

    def _stats_message(self, stats, obj_count):
        return (
            f"已清理 {obj_count} 个对象 | "
            f"重复点 {stats.get('removed_doubles', 0)} | "
            f"短边 {stats.get('deleted_short_edges', 0)} | "
            f"共线点 {stats.get('dissolved_collinear', 0)} | "
            f"孤立点 {stats.get('removed_loose_verts', 0)}"
        )

    # ------------------------------------------------------------------
    # Execute / UI
    # ------------------------------------------------------------------

    def execute(self, context):
        active = context.active_object
        total_stats = {
            "removed_doubles": 0,
            "deleted_short_edges": 0,
            "dissolved_collinear": 0,
            "removed_loose_verts": 0,
            "normals_recalc": False,
        }

        processed = []

        if active and active.type == "MESH" and active.mode == "EDIT":
            stats = self._clean_edit_mode_active(context)

            if stats:
                total_stats = self._merge_stats(total_stats, stats)
                processed.append(active)
        else:
            objs = self._selected_mesh_objects(context)

            if not objs:
                self.report({'WARNING'}, "请先选择 Mesh 对象，或进入 Mesh 编辑模式")
                return {'CANCELLED'}

            try:
                if active and active.mode != "OBJECT":
                    bpy.ops.object.mode_set(mode='OBJECT')
            except Exception:
                pass

            for obj in objs:
                stats = self._clean_object_mode_obj(obj)
                if stats:
                    total_stats = self._merge_stats(total_stats, stats)
                    processed.append(obj)

            if self.keep_selection:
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
            self.report({'ERROR'}, "没有成功清理任何对象")
            return {'CANCELLED'}

        try:
            bpy.ops.ed.undo_push(message="SU Mesh Clean")
        except Exception:
            pass

        msg = self._stats_message(total_stats, len(processed))
        self.report({'INFO'}, msg)
        print(f"[SU MeshClean] {msg}")
        return {'FINISHED'}

    def invoke(self, context, event):
        active = context.active_object

        if active and active.type == "MESH" and active.mode == "EDIT":
            return context.window_manager.invoke_props_dialog(self, width=450)

        objs = self._selected_mesh_objects(context)

        if not objs:
            self.report({'WARNING'}, "请先选择 Mesh 对象，或进入 Mesh 编辑模式")
            return {'CANCELLED'}

        return context.window_manager.invoke_props_dialog(self, width=450)

    def draw(self, context):
        layout = self.layout

        layout.label(text="SU 网格清理工具")

        merge_box = layout.box()
        merge_box.label(text="重复点 / 碎边")
        merge_box.prop(self, "remove_doubles")
        if self.remove_doubles:
            merge_box.prop(self, "merge_threshold_mm")

        merge_box.prop(self, "delete_short_edges")
        if self.delete_short_edges:
            merge_box.prop(self, "short_edge_threshold_mm")

        layout.separator()

        col_box = layout.box()
        col_box.label(text="共线点")
        col_box.prop(self, "dissolve_collinear")
        if self.dissolve_collinear:
            col_box.prop(self, "collinear_angle_deg")
            col_box.prop(self, "collinear_wire_only")

        layout.separator()

        other_box = layout.box()
        other_box.label(text="其他")
        other_box.prop(self, "remove_loose_verts")
        other_box.prop(self, "recalc_normals")
        other_box.prop(self, "keep_selection")

        layout.separator()
        layout.label(text="建议：曲线转 Mesh 后先清理，再封面。")


def register():
    bpy.utils.register_class(SUMeshCleanTool)


def unregister():
    bpy.utils.unregister_class(SUMeshCleanTool)
