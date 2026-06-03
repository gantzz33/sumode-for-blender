
# su_modeling_mode/tools/face_fill_tool.py
# -*- coding: utf-8 -*-
"""
SU Face Fill Tool V1

用途：
- 从闭合边界自动生成面；
- 适合曲线转 Mesh 后、线工具画出闭合轮廓后、模型缺面修复时使用；
- 是“圆弧 / 曲线 → Mesh → 面 → 推拉”工作流的重要补充。

支持：
1. Object Mode：
   - 对选中的 Mesh 对象进行封面；
   - 默认只处理“无面边线”（edge.link_faces == 0）；
   - 适合 Curve 转 Mesh 后的闭合边界。

2. Edit Mode：
   - 对当前激活 Mesh 进行封面；
   - 可优先处理选中边；
   - 如果没有选中边，则按设置处理可用边界。

核心逻辑：
- 收集候选边；
- 根据边构建顶点邻接；
- 查找所有简单闭合 loop；
- 对每个 loop 尝试 bm.faces.new(loop_verts)；
- 重算法线；
- 更新 Mesh。

限制：
- V1 面向单个平面内的简单闭合 loop；
- 自交边界、多分支网络、嵌套洞口不保证一次成功；
- 复杂多洞轮廓后续需要“多 loop 填面 / 布尔式面生成”工具。
"""

import bpy
import bmesh
from bpy.props import BoolProperty, EnumProperty


class SUFaceFillTool(bpy.types.Operator):
    bl_idname = "su_mode.face_fill_tool"
    bl_label = "SU Face Fill Tool"
    bl_description = "从闭合边界自动生成面"
    bl_options = {'REGISTER', 'UNDO'}

    use_selected_edges: BoolProperty(
        name="优先使用选中边",
        description="编辑模式下优先只用选中的边来封面",
        default=True,
    )

    edge_source: EnumProperty(
        name="边界来源",
        description="选择哪些边参与封面",
        items=[
            ("NO_FACE", "无面边线", "只使用没有任何面的边，适合曲线转 Mesh 后封面"),
            ("BOUNDARY", "开放边界", "使用少于两个面的边，包括洞口边界"),
            ("ALL", "全部边", "使用全部边，适合手动画出的简单闭合轮廓"),
        ],
        default="NO_FACE",
    )

    remove_doubles: BoolProperty(
        name="删除重复点",
        description="封面前先合并距离很近的顶点",
        default=True,
    )

    merge_threshold_mm: bpy.props.FloatProperty(
        name="合并阈值 mm",
        description="删除重复点的距离阈值",
        default=1.0,
        min=0.0,
        max=100000.0,
    )

    recalc_normals: BoolProperty(
        name="重算法线",
        description="封面完成后重算法线",
        default=True,
    )

    select_new_faces: BoolProperty(
        name="选中新面",
        description="封面后在编辑模式中选中新生成的面",
        default=True,
    )

    # ------------------------------------------------------------------
    # Utilities
    # ------------------------------------------------------------------

    def _merge_threshold(self):
        return max(0.0, float(self.merge_threshold_mm) / 1000.0)

    def _selected_mesh_objects(self, context):
        return [obj for obj in context.selected_objects if obj and obj.type == "MESH"]

    def _candidate_edges(self, bm, edit_mode=False):
        """
        按设置获取候选边。
        """
        bm.edges.ensure_lookup_table()

        if edit_mode and self.use_selected_edges:
            selected = [e for e in bm.edges if e.select]
            if selected:
                return selected

        if self.edge_source == "NO_FACE":
            return [e for e in bm.edges if len(e.link_faces) == 0]

        if self.edge_source == "BOUNDARY":
            return [e for e in bm.edges if len(e.link_faces) < 2]

        return list(bm.edges)

    def _build_adjacency(self, edges):
        adj = {}

        for e in edges:
            if len(e.verts) != 2:
                continue

            a, b = e.verts

            if a not in adj:
                adj[a] = []
            if b not in adj:
                adj[b] = []

            adj[a].append((e, b))
            adj[b].append((e, a))

        return adj

    def _edge_key(self, e):
        return tuple(sorted([e.verts[0].index, e.verts[1].index]))

    def _find_closed_loops(self, bm, edges):
        """
        从候选边中查找闭合 loop。
        V1 主要处理每个顶点度数为 2 的简单闭合环。
        对多个独立闭合环会分别返回。
        """
        if not edges:
            return []

        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()

        adj = self._build_adjacency(edges)
        edge_set = set(self._edge_key(e) for e in edges)
        visited_edges = set()
        loops = []

        for edge in edges:
            ek = self._edge_key(edge)

            if ek in visited_edges:
                continue

            start = edge.verts[0]
            curr = edge.verts[1]
            prev = start

            loop = [start, curr]
            visited_edges.add(ek)

            valid = True
            max_steps = len(edges) + 5

            for _ in range(max_steps):
                if curr not in adj:
                    valid = False
                    break

                neighbors = adj[curr]

                next_vert = None
                next_edge = None

                for e, other in neighbors:
                    ekey = self._edge_key(e)

                    if other is prev:
                        continue

                    if ekey in visited_edges and other is not start:
                        continue

                    next_vert = other
                    next_edge = e
                    break

                if next_vert is None or next_edge is None:
                    valid = False
                    break

                next_key = self._edge_key(next_edge)

                if next_vert is start:
                    visited_edges.add(next_key)

                    # 闭合成功。
                    if len(loop) >= 3:
                        loops.append(loop)
                    break

                if next_vert in loop:
                    valid = False
                    break

                loop.append(next_vert)
                visited_edges.add(next_key)

                prev = curr
                curr = next_vert

            if not valid:
                continue

        # 去重：同一组顶点只保留一次
        unique = []
        seen = set()

        for loop in loops:
            key = tuple(sorted(v.index for v in loop))
            if key in seen:
                continue
            seen.add(key)
            unique.append(loop)

        # 按 loop 顶点数量从少到多，避免复杂场景中外环先占用。
        unique.sort(key=len)

        return unique

    def _face_exists_for_loop(self, bm, loop):
        """
        简单检查是否已经存在完全相同顶点集合的面。
        """
        loop_set = set(loop)

        for f in bm.faces:
            if len(f.verts) != len(loop):
                continue

            if set(f.verts) == loop_set:
                return True

        return False

    def _new_face_safe(self, bm, loop):
        if len(loop) < 3:
            return None

        if self._face_exists_for_loop(bm, loop):
            return None

        try:
            return bm.faces.new(loop)
        except ValueError:
            try:
                return bm.faces.new(list(reversed(loop)))
            except Exception:
                return None
        except Exception:
            try:
                return bm.faces.new(list(reversed(loop)))
            except Exception:
                return None

    def _fill_bmesh(self, bm, edit_mode=False):
        """
        返回新建 face 列表。
        """
        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        bm.faces.ensure_lookup_table()

        if self.remove_doubles and self._merge_threshold() > 0:
            try:
                bmesh.ops.remove_doubles(
                    bm,
                    verts=list(bm.verts),
                    dist=self._merge_threshold()
                )
            except Exception as e:
                print(f"[SU FaceFill] remove doubles failed: {e}")

            bm.verts.ensure_lookup_table()
            bm.edges.ensure_lookup_table()
            bm.faces.ensure_lookup_table()

        edges = self._candidate_edges(bm, edit_mode=edit_mode)

        if not edges:
            return []

        loops = self._find_closed_loops(bm, edges)

        if not loops:
            return []

        new_faces = []

        for loop in loops:
            f = self._new_face_safe(bm, loop)
            if f:
                new_faces.append(f)

        if new_faces:
            if self.recalc_normals:
                try:
                    bm.normal_update()
                    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
                except Exception as e:
                    print(f"[SU FaceFill] recalc normals failed: {e}")

            if edit_mode and self.select_new_faces:
                try:
                    for v in bm.verts:
                        v.select = False
                    for e in bm.edges:
                        e.select = False
                    for f in bm.faces:
                        f.select = False

                    for f in new_faces:
                        f.select = True
                except Exception:
                    pass

        return new_faces

    # ------------------------------------------------------------------
    # Object mode
    # ------------------------------------------------------------------

    def _fill_object_mode_obj(self, obj):
        if not obj or obj.type != "MESH":
            return 0

        bm = bmesh.new()
        bm.from_mesh(obj.data)

        try:
            faces = self._fill_bmesh(bm, edit_mode=False)

            if faces:
                bm.to_mesh(obj.data)
                obj.data.update()

            return len(faces)

        except Exception as e:
            print(f"[SU FaceFill] object mode failed {obj.name}: {e}")
            return 0

        finally:
            bm.free()

    # ------------------------------------------------------------------
    # Edit mode
    # ------------------------------------------------------------------

    def _fill_edit_mode_active(self, context):
        obj = context.active_object

        if not obj or obj.type != "MESH" or obj.mode != "EDIT":
            return 0

        bm = bmesh.from_edit_mesh(obj.data)

        try:
            faces = self._fill_bmesh(bm, edit_mode=True)

            if faces:
                bmesh.update_edit_mesh(obj.data, loop_triangles=False, destructive=True)

            return len(faces)

        except Exception as e:
            print(f"[SU FaceFill] edit mode failed {obj.name}: {e}")
            return 0

    # ------------------------------------------------------------------
    # Execute / UI
    # ------------------------------------------------------------------

    def execute(self, context):
        total_faces = 0

        active = context.active_object

        if active and active.type == "MESH" and active.mode == "EDIT":
            total_faces = self._fill_edit_mode_active(context)
        else:
            objs = self._selected_mesh_objects(context)

            if not objs:
                self.report({'WARNING'}, "请先选择 Mesh 对象，或在编辑模式选中闭合边")
                return {'CANCELLED'}

            try:
                if active and active.mode != "OBJECT":
                    bpy.ops.object.mode_set(mode='OBJECT')
            except Exception:
                pass

            for obj in objs:
                total_faces += self._fill_object_mode_obj(obj)

        if total_faces <= 0:
            self.report({'WARNING'}, "没有找到可封面的闭合边界")
            return {'CANCELLED'}

        try:
            bpy.ops.ed.undo_push(message="SU Face Fill")
        except Exception:
            pass

        self.report({'INFO'}, f"已生成 {total_faces} 个面")
        print(f"[SU FaceFill] created faces={total_faces}")
        return {'FINISHED'}

    def invoke(self, context, event):
        active = context.active_object

        if active and active.type == "MESH" and active.mode == "EDIT":
            return context.window_manager.invoke_props_dialog(self, width=430)

        objs = self._selected_mesh_objects(context)

        if not objs:
            self.report({'WARNING'}, "请先选择 Mesh 对象，或在编辑模式选中闭合边")
            return {'CANCELLED'}

        return context.window_manager.invoke_props_dialog(self, width=430)

    def draw(self, context):
        layout = self.layout

        layout.label(text="SU 封面工具")

        col = layout.column(align=True)
        col.prop(self, "edge_source")
        col.prop(self, "use_selected_edges")

        layout.separator()

        clean_box = layout.box()
        clean_box.label(text="清理")
        clean_box.prop(self, "remove_doubles")
        if self.remove_doubles:
            clean_box.prop(self, "merge_threshold_mm")

        layout.separator()

        result_box = layout.box()
        result_box.label(text="结果")
        result_box.prop(self, "recalc_normals")
        result_box.prop(self, "select_new_faces")

        layout.separator()

        if self.edge_source == "NO_FACE":
            layout.label(text="当前：只封无面边线，适合曲线转 Mesh。")
        elif self.edge_source == "BOUNDARY":
            layout.label(text="当前：可处理洞口边界。")
        else:
            layout.label(text="当前：全部边参与，适合简单闭合线框。")


def register():
    bpy.utils.register_class(SUFaceFillTool)


def unregister():
    bpy.utils.unregister_class(SUFaceFillTool)
