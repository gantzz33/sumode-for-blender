
# su_modeling_mode/tools/curve_to_mesh_tool.py
# -*- coding: utf-8 -*-
"""
SU Curve To Mesh Tool V4

基于 V3 增强：
1. Curve 转 Mesh；
2. 自动删除重复点；
3. 自动闭合首尾；
4. 自动填面；
5. 新增：转换后的 Mesh 对象自动把 Origin 设置到网格几何中心；
6. Origin 居中时保持模型视觉位置不变。

适配：
- Arc Tool V5 生成的 Curve；
- 普通 Blender Curve；
- 单条简单闭合曲线。
"""

import bpy
import bmesh
from mathutils import Vector
from bpy.props import BoolProperty, IntProperty, FloatProperty


class SUCurveToMeshTool(bpy.types.Operator):
    bl_idname = "su_mode.curve_to_mesh_tool"
    bl_label = "SU Curve To Mesh"
    bl_description = "将选中的 Curve 转换为 Mesh，并可自动闭合/填面/居中质点"
    bl_options = {'REGISTER', 'UNDO'}

    keep_original: BoolProperty(
        name="保留原曲线",
        description="复制 Curve 后转换副本，避免破坏原始曲线",
        default=True,
    )

    select_result: BoolProperty(
        name="选中转换结果",
        description="转换完成后自动选中生成的 Mesh",
        default=True,
    )

    resolution_u: IntProperty(
        name="曲线分辨率",
        description="转换前设置 Curve resolution_u",
        default=32,
        min=1,
        max=256,
    )

    render_resolution_u: IntProperty(
        name="渲染分辨率",
        description="转换前设置 Curve render_resolution_u",
        default=32,
        min=1,
        max=256,
    )

    remove_doubles: BoolProperty(
        name="删除重复点",
        description="合并距离很近的顶点",
        default=True,
    )

    merge_threshold_mm: FloatProperty(
        name="合并阈值 mm",
        description="删除重复点距离",
        default=2.0,
        min=0.0,
        max=100000.0,
    )

    auto_close: BoolProperty(
        name="自动闭合首尾",
        description="若首尾端点接近，自动连接成闭合边界",
        default=True,
    )

    close_threshold_mm: FloatProperty(
        name="闭合阈值 mm",
        description="首尾端点距离小于该值时自动闭合",
        default=150.0,
        min=0.0,
        max=1000000.0,
    )

    fill_closed: BoolProperty(
        name="闭合曲线自动成面",
        description="单条闭合边界自动填面",
        default=True,
    )

    recalc_normals: BoolProperty(
        name="重算法线",
        description="填面后重算法线",
        default=True,
    )

    center_origin: BoolProperty(
        name="质点移到几何中心",
        description="转换后把对象 Origin 设置到 Mesh 几何中心，保持模型位置不变",
        default=True,
    )

    apply_transform: BoolProperty(
        name="应用变换",
        description="转换后应用 Location/Rotation/Scale",
        default=False,
    )

    # ------------------------------------------------------------------
    # Selection / conversion
    # ------------------------------------------------------------------

    def _selected_curve_objects(self, context):
        return [obj for obj in context.selected_objects if obj and obj.type == "CURVE"]

    def _safe_set_curve_resolution(self, obj):
        try:
            obj.data.resolution_u = int(self.resolution_u)
            obj.data.render_resolution_u = int(self.render_resolution_u)
        except Exception as e:
            print(f"[SU CurveToMesh] set resolution failed: {obj.name}: {e}")

    def _duplicate_curve(self, context, obj):
        new_obj = obj.copy()
        new_obj.data = obj.data.copy()
        new_obj.name = f"{obj.name}_MeshSource"
        new_obj.data.name = f"{obj.data.name}_MeshSource"
        context.collection.objects.link(new_obj)
        new_obj.matrix_world = obj.matrix_world.copy()
        return new_obj

    def _convert_one(self, context, obj):
        try:
            bpy.ops.object.mode_set(mode='OBJECT')
        except Exception:
            pass

        bpy.ops.object.select_all(action='DESELECT')
        obj.select_set(True)
        context.view_layer.objects.active = obj

        try:
            bpy.ops.object.convert(target='MESH')
        except Exception as e:
            print(f"[SU CurveToMesh] convert failed: {obj.name}: {e}")
            return None

        result = context.view_layer.objects.active

        if result and result.type == "MESH":
            result.name = result.name.replace("_MeshSource", "_Mesh")
            result.data.name = f"{result.name}_Data"
            return result

        return None

    def _apply_object_transform(self, context, obj):
        if not obj or obj.type != "MESH":
            return
        try:
            bpy.ops.object.select_all(action='DESELECT')
            obj.select_set(True)
            context.view_layer.objects.active = obj
            bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
        except Exception as e:
            print(f"[SU CurveToMesh] apply transform failed: {obj.name}: {e}")

    # ------------------------------------------------------------------
    # Origin center
    # ------------------------------------------------------------------

    def _center_origin_to_mesh_geometry(self, obj):
        """
        把 Mesh 对象 origin 移到几何中心，同时保持视觉位置不变。

        算法：
        - 计算所有顶点世界包围盒中心；
        - 把对象 matrix_world.translation 改到中心；
        - 将所有顶点坐标变换到新的对象局部空间；
        - 这样视觉不动，但 origin 在几何中心。
        """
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
            print(f"[SU CurveToMesh] origin centered: {obj.name}")
            return True

        except Exception as e:
            print(f"[SU CurveToMesh] center origin failed: {e}")
            return False

    # ------------------------------------------------------------------
    # Mesh cleanup / close / fill
    # ------------------------------------------------------------------

    def _merge_threshold(self):
        return max(0.0, float(self.merge_threshold_mm) / 1000.0)

    def _close_threshold(self):
        return max(0.0, float(self.close_threshold_mm) / 1000.0)

    def _edge_adjacency(self, bm):
        adj = {v: [] for v in bm.verts}
        for e in bm.edges:
            if len(e.verts) != 2:
                continue
            a, b = e.verts
            adj[a].append((e, b))
            adj[b].append((e, a))
        return adj

    def _remove_doubles(self, bm):
        if not self.remove_doubles:
            return False

        dist = self._merge_threshold()
        if dist <= 0:
            return False

        try:
            bmesh.ops.remove_doubles(bm, verts=list(bm.verts), dist=dist)
            print(f"[SU CurveToMesh] remove doubles dist={dist:.6f}")
            return True
        except Exception as e:
            print(f"[SU CurveToMesh] remove doubles failed: {e}")
            return False

    def _auto_close_open_chain(self, bm):
        if not self.auto_close:
            return False

        threshold = self._close_threshold()
        if threshold <= 0:
            return False

        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()

        if len(bm.verts) < 3:
            return False

        adj = self._edge_adjacency(bm)
        endpoints = [v for v, items in adj.items() if len(items) == 1]

        if len(endpoints) != 2:
            return False

        a, b = endpoints
        dist = (a.co - b.co).length

        if dist > threshold:
            print(f"[SU CurveToMesh] endpoints too far: {dist:.6f} > {threshold:.6f}")
            return False

        mid = (a.co + b.co) * 0.5
        a.co = mid
        b.co = mid

        try:
            bm.edges.new((a, b))
            print(f"[SU CurveToMesh] auto closed endpoints dist={dist:.6f}")
            return True
        except ValueError:
            return False
        except Exception as e:
            print(f"[SU CurveToMesh] auto close failed: {e}")
            return False

    def _ordered_closed_loop_verts(self, bm):
        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()

        if len(bm.verts) < 3 or len(bm.edges) < 3:
            return []

        if len(bm.faces) > 0:
            return []

        adj = self._edge_adjacency(bm)
        used = [v for v in bm.verts if len(adj.get(v, [])) > 0]

        if len(used) < 3:
            return []

        for v in used:
            if len(adj.get(v, [])) != 2:
                return []

        start = used[0]
        ordered = [start]
        prev = None
        curr = start

        max_steps = len(used) + 5

        for _ in range(max_steps):
            neighbors = adj[curr]
            next_v = None

            for edge, other in neighbors:
                if other is not prev:
                    next_v = other
                    break

            if next_v is None:
                return []

            if next_v is start:
                if len(ordered) == len(used):
                    return ordered
                return []

            if next_v in ordered:
                return []

            ordered.append(next_v)
            prev = curr
            curr = next_v

        return []

    def _fill_single_closed_loop(self, bm):
        if not self.fill_closed:
            return False

        loop = self._ordered_closed_loop_verts(bm)
        if len(loop) < 3:
            print("[SU CurveToMesh] no single closed loop found")
            return False

        try:
            bm.faces.new(loop)
            print(f"[SU CurveToMesh] filled loop verts={len(loop)}")
            return True
        except ValueError:
            try:
                bm.faces.new(list(reversed(loop)))
                print(f"[SU CurveToMesh] filled reversed loop verts={len(loop)}")
                return True
            except Exception as e:
                print(f"[SU CurveToMesh] fill reversed failed: {e}")
                return False
        except Exception as e:
            print(f"[SU CurveToMesh] fill failed: {e}")
            return False

    def _cleanup_and_fill_mesh(self, obj):
        if not obj or obj.type != "MESH":
            return False

        mesh = obj.data
        bm = bmesh.new()
        bm.from_mesh(mesh)

        try:
            bm.verts.ensure_lookup_table()
            bm.edges.ensure_lookup_table()
            bm.faces.ensure_lookup_table()

            changed = False

            if self._remove_doubles(bm):
                changed = True

            bm.verts.ensure_lookup_table()
            bm.edges.ensure_lookup_table()
            bm.faces.ensure_lookup_table()

            if self._auto_close_open_chain(bm):
                changed = True

            bm.verts.ensure_lookup_table()
            bm.edges.ensure_lookup_table()
            bm.faces.ensure_lookup_table()

            if self._remove_doubles(bm):
                changed = True

            bm.verts.ensure_lookup_table()
            bm.edges.ensure_lookup_table()
            bm.faces.ensure_lookup_table()

            if self._fill_single_closed_loop(bm):
                changed = True

            if self.recalc_normals:
                try:
                    bm.normal_update()
                    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
                    changed = True
                except Exception as e:
                    print(f"[SU CurveToMesh] recalc normals failed: {e}")

            if changed:
                bm.to_mesh(mesh)
                mesh.update()

            return changed

        except Exception as e:
            print(f"[SU CurveToMesh] cleanup/fill failed: {obj.name}: {e}")
            return False
        finally:
            bm.free()

    # ------------------------------------------------------------------
    # Execute / UI
    # ------------------------------------------------------------------

    def execute(self, context):
        curves = self._selected_curve_objects(context)

        if not curves:
            self.report({'WARNING'}, "请先选择至少一个 Curve 对象")
            return {'CANCELLED'}

        original_active = context.view_layer.objects.active
        results = []

        for curve_obj in curves:
            self._safe_set_curve_resolution(curve_obj)

            if self.keep_original:
                work_obj = self._duplicate_curve(context, curve_obj)
                self._safe_set_curve_resolution(work_obj)
            else:
                work_obj = curve_obj

            result = self._convert_one(context, work_obj)

            if result:
                if self.apply_transform:
                    self._apply_object_transform(context, result)

                self._cleanup_and_fill_mesh(result)

                if self.center_origin:
                    self._center_origin_to_mesh_geometry(result)

                results.append(result)

        if self.select_result:
            bpy.ops.object.select_all(action='DESELECT')
            for obj in results:
                if obj and obj.name in bpy.data.objects:
                    obj.select_set(True)
            if results:
                context.view_layer.objects.active = results[0]
        else:
            bpy.ops.object.select_all(action='DESELECT')
            for obj in curves:
                if obj and obj.name in bpy.data.objects:
                    obj.select_set(True)
            if original_active and original_active.name in bpy.data.objects:
                context.view_layer.objects.active = original_active

        if not results:
            self.report({'ERROR'}, "没有成功转换任何 Curve")
            return {'CANCELLED'}

        self.report({'INFO'}, f"已转换 {len(results)} 个 Curve 为 Mesh")
        print(f"[SU CurveToMesh] converted {len(results)} curves")
        return {'FINISHED'}

    def invoke(self, context, event):
        curves = self._selected_curve_objects(context)

        if not curves:
            self.report({'WARNING'}, "请先选择至少一个 Curve 对象")
            return {'CANCELLED'}

        return context.window_manager.invoke_props_dialog(self, width=470)

    def draw(self, context):
        layout = self.layout
        layout.label(text="SU 曲线转网格")

        col = layout.column(align=True)
        col.prop(self, "keep_original")
        col.prop(self, "select_result")

        layout.separator()

        res_box = layout.box()
        res_box.label(text="转换分辨率")
        res_box.prop(self, "resolution_u")
        res_box.prop(self, "render_resolution_u")

        layout.separator()

        clean_box = layout.box()
        clean_box.label(text="闭合与填面")
        clean_box.prop(self, "remove_doubles")
        if self.remove_doubles:
            clean_box.prop(self, "merge_threshold_mm")

        clean_box.prop(self, "auto_close")
        if self.auto_close:
            clean_box.prop(self, "close_threshold_mm")

        clean_box.prop(self, "fill_closed")
        clean_box.prop(self, "recalc_normals")

        layout.separator()

        origin_box = layout.box()
        origin_box.label(text="质点 / 变换")
        origin_box.prop(self, "center_origin")
        origin_box.prop(self, "apply_transform")

        layout.separator()
        layout.label(text="提示：默认会把 Mesh 质点放到几何中心。")


def register():
    bpy.utils.register_class(SUCurveToMeshTool)


def unregister():
    bpy.utils.unregister_class(SUCurveToMeshTool)
