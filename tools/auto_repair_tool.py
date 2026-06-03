
# su_modeling_mode/tools/auto_repair_tool.py
# -*- coding: utf-8 -*-
"""
SU Auto Repair Tool V1

用途：
- 一键执行基础拓扑修复；
- 整合当前阶段常用的安全修复流程：
  1. 删除重复点；
  2. 删除极短碎边；
  3. 删除孤立点；
  4. 自动闭合小缝隙；
  5. 自动封闭简单闭合边界；
  6. 重算法线；
  7. 可选把质点移动到几何中心。

适用场景：
- 曲线转 Mesh 后；
- 封面前；
- 推拉前；
- 模型检查发现无面边 / 小缝隙 / 孤立点后；
- 一些由线段、圆弧、曲线生成的简单闭合边界。

设计原则：
- V1 只做“安全修复”；
- 不做复杂布尔；
- 不处理自交、多洞嵌套、多分支复杂拓扑；
- 复杂情况仍建议：
  模型检查 → 网格清理 → 封面 → 手动修正。
"""

import bpy
import bmesh
from mathutils import Vector
from bpy.props import (
    BoolProperty,
    FloatProperty,
)


class SUAutoRepairTool(bpy.types.Operator):
    bl_idname = "su_mode.auto_repair_tool"
    bl_label = "SU Auto Repair Tool"
    bl_description = "一键基础修复 Mesh：清理、闭合、封面、重算法线、质点居中"
    bl_options = {'REGISTER', 'UNDO'}

    remove_doubles: BoolProperty(
        name="删除重复点",
        description="合并距离很近的顶点",
        default=True,
    )

    merge_threshold_mm: FloatProperty(
        name="重复点阈值 mm",
        description="删除重复点距离阈值",
        default=1.0,
        min=0.0,
        max=100000.0,
    )

    delete_short_edges: BoolProperty(
        name="删除极短碎边",
        description="删除长度小于阈值的碎边",
        default=True,
    )

    short_edge_threshold_mm: FloatProperty(
        name="短边阈值 mm",
        description="极短碎边阈值",
        default=0.5,
        min=0.0,
        max=100000.0,
    )

    remove_loose_verts: BoolProperty(
        name="删除孤立点",
        description="删除没有连接任何边和面的孤立顶点",
        default=True,
    )

    auto_close_gaps: BoolProperty(
        name="自动闭合小缝隙",
        description="若开放边界首尾端点距离小于阈值，自动连接",
        default=True,
    )

    close_threshold_mm: FloatProperty(
        name="闭合阈值 mm",
        description="开放边界端点距离小于该值时自动闭合",
        default=5.0,
        min=0.0,
        max=1000000.0,
    )

    fill_closed_loops: BoolProperty(
        name="自动封面",
        description="对简单闭合边界自动生成面",
        default=True,
    )

    fill_only_no_face_edges: BoolProperty(
        name="只封无面边界",
        description="开启后只使用没有面的边来封面，适合曲线转 Mesh",
        default=True,
    )

    recalc_normals: BoolProperty(
        name="重算法线",
        description="修复完成后重新计算法线",
        default=True,
    )

    center_origin: BoolProperty(
        name="质点居中",
        description="修复后把对象 Origin 移到几何中心，保持模型位置不变",
        default=True,
    )

    keep_selection: BoolProperty(
        name="保持选中对象",
        description="修复完成后保持处理过的对象选中",
        default=True,
    )

    # ------------------------------------------------------------------
    # Thresholds
    # ------------------------------------------------------------------

    def _merge_threshold(self):
        return max(0.0, float(self.merge_threshold_mm) / 1000.0)

    def _short_edge_threshold(self):
        return max(0.0, float(self.short_edge_threshold_mm) / 1000.0)

    def _close_threshold(self):
        return max(0.0, float(self.close_threshold_mm) / 1000.0)

    # ------------------------------------------------------------------
    # Selection
    # ------------------------------------------------------------------

    def _selected_mesh_objects(self, context):
        return [
            obj for obj in context.selected_objects
            if obj and obj.type == "MESH"
        ]

    # ------------------------------------------------------------------
    # Mesh repair helpers
    # ------------------------------------------------------------------

    def _remove_doubles(self, bm):
        if not self.remove_doubles:
            return 0

        dist = self._merge_threshold()
        if dist <= 0:
            return 0

        before = len(bm.verts)

        try:
            bmesh.ops.remove_doubles(bm, verts=list(bm.verts), dist=dist)
            bm.verts.ensure_lookup_table()
            return max(0, before - len(bm.verts))
        except Exception as e:
            print(f"[SU AutoRepair] remove doubles failed: {e}")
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
            bmesh.ops.delete(bm, geom=edges, context='EDGES')
            return len(edges)
        except Exception as e:
            print(f"[SU AutoRepair] delete short edges failed: {e}")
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
            bmesh.ops.delete(bm, geom=verts, context='VERTS')
            return len(verts)
        except Exception as e:
            print(f"[SU AutoRepair] remove loose verts failed: {e}")
            return 0

    def _edge_adjacency(self, bm, edges=None):
        if edges is None:
            edges = list(bm.edges)

        adj = {}

        for e in edges:
            if not e.is_valid or len(e.verts) != 2:
                continue

            a, b = e.verts

            adj.setdefault(a, [])
            adj.setdefault(b, [])

            adj[a].append((e, b))
            adj[b].append((e, a))

        return adj

    def _auto_close_small_gaps(self, bm):
        """
        对简单开放链的小缝隙做自动闭合：
        - 找到所有度数为 1 的端点；
        - 端点两两按距离排序；
        - 距离小于阈值则新建边连接；
        - V1 避免复杂匹配，只做贪心最近配对。
        """
        if not self.auto_close_gaps:
            return 0

        threshold = self._close_threshold()
        if threshold <= 0:
            return 0

        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()

        # 优先针对无面边线。如果没有无面边，再用边界边。
        candidate_edges = [e for e in bm.edges if len(e.link_faces) == 0]
        if not candidate_edges:
            candidate_edges = [e for e in bm.edges if len(e.link_faces) < 2]

        adj = self._edge_adjacency(bm, candidate_edges)
        endpoints = [v for v, items in adj.items() if len(items) == 1]

        if len(endpoints) < 2:
            return 0

        pairs = []

        for i, a in enumerate(endpoints):
            for b in endpoints[i + 1:]:
                d = (a.co - b.co).length
                if d <= threshold:
                    pairs.append((d, a, b))

        pairs.sort(key=lambda x: x[0])

        used = set()
        closed = 0

        for d, a, b in pairs:
            if a in used or b in used:
                continue

            try:
                bm.edges.new((a, b))
                used.add(a)
                used.add(b)
                closed += 1
                print(f"[SU AutoRepair] closed gap dist={d:.6f}")
            except ValueError:
                used.add(a)
                used.add(b)
            except Exception as e:
                print(f"[SU AutoRepair] close gap failed: {e}")

        return closed

    def _candidate_fill_edges(self, bm):
        if self.fill_only_no_face_edges:
            return [e for e in bm.edges if e.is_valid and len(e.link_faces) == 0]

        return [e for e in bm.edges if e.is_valid and len(e.link_faces) < 2]

    def _edge_key(self, e):
        return tuple(sorted((e.verts[0].index, e.verts[1].index)))

    def _find_simple_closed_loops(self, bm, edges):
        if not edges:
            return []

        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()

        adj = self._edge_adjacency(bm, edges)
        visited_edges = set()
        loops = []

        for edge in edges:
            key = self._edge_key(edge)

            if key in visited_edges:
                continue

            start = edge.verts[0]
            curr = edge.verts[1]
            prev = start
            loop = [start, curr]
            visited_edges.add(key)

            valid = True
            max_steps = len(edges) + 5

            for _ in range(max_steps):
                neighbors = adj.get(curr, [])

                next_edge = None
                next_vert = None

                for e, other in neighbors:
                    ekey = self._edge_key(e)

                    if other is prev:
                        continue

                    if ekey in visited_edges and other is not start:
                        continue

                    next_edge = e
                    next_vert = other
                    break

                if next_edge is None or next_vert is None:
                    valid = False
                    break

                nkey = self._edge_key(next_edge)

                if next_vert is start:
                    visited_edges.add(nkey)
                    if len(loop) >= 3:
                        loops.append(loop)
                    break

                if next_vert in loop:
                    valid = False
                    break

                loop.append(next_vert)
                visited_edges.add(nkey)

                prev = curr
                curr = next_vert

            if not valid:
                continue

        unique = []
        seen = set()

        for loop in loops:
            k = tuple(sorted(v.index for v in loop))
            if k in seen:
                continue
            seen.add(k)
            unique.append(loop)

        unique.sort(key=len)
        return unique

    def _face_exists_for_loop(self, bm, loop):
        loop_set = set(loop)

        for f in bm.faces:
            if len(f.verts) != len(loop):
                continue
            if set(f.verts) == loop_set:
                return True

        return False

    def _fill_closed_loops(self, bm):
        if not self.fill_closed_loops:
            return 0

        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        bm.faces.ensure_lookup_table()

        edges = self._candidate_fill_edges(bm)
        loops = self._find_simple_closed_loops(bm, edges)

        if not loops:
            return 0

        count = 0

        for loop in loops:
            if self._face_exists_for_loop(bm, loop):
                continue

            try:
                bm.faces.new(loop)
                count += 1
            except ValueError:
                try:
                    bm.faces.new(list(reversed(loop)))
                    count += 1
                except Exception:
                    pass
            except Exception:
                try:
                    bm.faces.new(list(reversed(loop)))
                    count += 1
                except Exception:
                    pass

        return count

    def _recalc_normals(self, bm):
        if not self.recalc_normals:
            return False

        try:
            bm.normal_update()
            bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
            return True
        except Exception as e:
            print(f"[SU AutoRepair] recalc normals failed: {e}")
            return False

    def _repair_bmesh(self, bm):
        stats = {
            "removed_doubles": 0,
            "deleted_short_edges": 0,
            "removed_loose_verts": 0,
            "closed_gaps": 0,
            "filled_faces": 0,
            "normals_recalc": False,
        }

        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        bm.faces.ensure_lookup_table()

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

        stats["closed_gaps"] += self._auto_close_small_gaps(bm)

        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        bm.faces.ensure_lookup_table()

        # 连接后再合并一次，修复很小缝隙。
        stats["removed_doubles"] += self._remove_doubles(bm)

        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        bm.faces.ensure_lookup_table()

        stats["filled_faces"] += self._fill_closed_loops(bm)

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
    # Origin center
    # ------------------------------------------------------------------

    def _center_origin_to_mesh_geometry(self, obj):
        if not self.center_origin:
            return False

        if not obj or obj.type != "MESH" or not obj.data.vertices:
            return False

        old_mw = obj.matrix_world.copy()
        pts = [old_mw @ v.co for v in obj.data.vertices]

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

        center_world = (min_v + max_v) * 0.5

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
            print(f"[SU AutoRepair] center origin failed {obj.name}: {e}")
            return False

    # ------------------------------------------------------------------
    # Object / Edit mode
    # ------------------------------------------------------------------

    def _repair_object_mode_obj(self, obj):
        if not obj or obj.type != "MESH":
            return None

        bm = bmesh.new()
        bm.from_mesh(obj.data)

        try:
            stats = self._repair_bmesh(bm)
            bm.to_mesh(obj.data)
            obj.data.update()

            self._center_origin_to_mesh_geometry(obj)

            return stats

        except Exception as e:
            print(f"[SU AutoRepair] object repair failed {obj.name}: {e}")
            return None

        finally:
            bm.free()

    def _repair_edit_mode_active(self, context):
        obj = context.active_object

        if not obj or obj.type != "MESH" or obj.mode != "EDIT":
            return None

        bm = bmesh.from_edit_mesh(obj.data)

        try:
            stats = self._repair_bmesh(bm)
            bmesh.update_edit_mesh(obj.data, loop_triangles=False, destructive=True)
            return stats

        except Exception as e:
            print(f"[SU AutoRepair] edit repair failed {obj.name}: {e}")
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
            f"修复 {obj_count} 个对象 | "
            f"重复点 {stats.get('removed_doubles', 0)} | "
            f"短边 {stats.get('deleted_short_edges', 0)} | "
            f"孤立点 {stats.get('removed_loose_verts', 0)} | "
            f"闭合缝隙 {stats.get('closed_gaps', 0)} | "
            f"生成面 {stats.get('filled_faces', 0)}"
        )

    # ------------------------------------------------------------------
    # Execute / UI
    # ------------------------------------------------------------------

    def execute(self, context):
        active = context.active_object

        total_stats = {
            "removed_doubles": 0,
            "deleted_short_edges": 0,
            "removed_loose_verts": 0,
            "closed_gaps": 0,
            "filled_faces": 0,
            "normals_recalc": False,
        }

        processed = []

        if active and active.type == "MESH" and active.mode == "EDIT":
            stats = self._repair_edit_mode_active(context)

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
                stats = self._repair_object_mode_obj(obj)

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
            self.report({'ERROR'}, "没有成功修复任何对象")
            return {'CANCELLED'}

        try:
            bpy.ops.ed.undo_push(message="SU Auto Repair")
        except Exception:
            pass

        msg = self._stats_message(total_stats, len(processed))
        self.report({'INFO'}, msg)
        print(f"[SU AutoRepair] {msg}")
        return {'FINISHED'}

    def invoke(self, context, event):
        active = context.active_object

        if active and active.type == "MESH" and active.mode == "EDIT":
            return context.window_manager.invoke_props_dialog(self, width=470)

        objs = self._selected_mesh_objects(context)

        if not objs:
            self.report({'WARNING'}, "请先选择 Mesh 对象，或进入 Mesh 编辑模式")
            return {'CANCELLED'}

        return context.window_manager.invoke_props_dialog(self, width=470)

    def draw(self, context):
        layout = self.layout

        layout.label(text="SU 自动修复工具")

        clean_box = layout.box()
        clean_box.label(text="清理")
        clean_box.prop(self, "remove_doubles")
        if self.remove_doubles:
            clean_box.prop(self, "merge_threshold_mm")

        clean_box.prop(self, "delete_short_edges")
        if self.delete_short_edges:
            clean_box.prop(self, "short_edge_threshold_mm")

        clean_box.prop(self, "remove_loose_verts")

        layout.separator()

        repair_box = layout.box()
        repair_box.label(text="闭合 / 封面")
        repair_box.prop(self, "auto_close_gaps")
        if self.auto_close_gaps:
            repair_box.prop(self, "close_threshold_mm")

        repair_box.prop(self, "fill_closed_loops")
        if self.fill_closed_loops:
            repair_box.prop(self, "fill_only_no_face_edges")

        layout.separator()

        finish_box = layout.box()
        finish_box.label(text="完成")
        finish_box.prop(self, "recalc_normals")
        finish_box.prop(self, "center_origin")
        finish_box.prop(self, "keep_selection")

        layout.separator()
        layout.label(text="建议：复杂模型先用模型检查工具定位问题。")


def register():
    bpy.utils.register_class(SUAutoRepairTool)


def unregister():
    bpy.utils.unregister_class(SUAutoRepairTool)
