
# su_modeling_mode/core/cleanup_ops.py
# -*- coding: utf-8 -*-
"""
SU Modeling Mode - Cleanup Ops V2

重要说明：
这个模块只建议作为“手动清理工具”使用，不再自动挂到画线/矩形切面之后。

原因：
SketchUp 风格建模里，共面分割线是有语义的。
例如在一个大面上画一条线，把面分成两个可独立推拉的面。
如果自动 dissolve 共面边，这条线会被清掉，表现为“切面失败”。

因此：
- 自动拓扑操作不要调用 cleanup_coplanar_edges；
- 只有用户明确点击“清理共面辅助线”时才使用；
- 清理前建议保存文件。
"""

import bpy
import bmesh
from mathutils import Vector

NORMAL_DOT_EPS = 0.9995
PLANE_DIST_EPS = 0.0005


def _safe_normal(v):
    if v.length < 1e-9:
        return Vector((0, 0, 1))
    return v.normalized()


def _face_center_world(obj, face):
    mw = obj.matrix_world
    return sum((mw @ v.co for v in face.verts), Vector((0, 0, 0))) / max(1, len(face.verts))


def _face_normal_world(obj, face):
    return _safe_normal(obj.matrix_world.to_3x3() @ face.normal)


def _faces_are_coplanar(obj, f1, f2):
    n1 = _face_normal_world(obj, f1)
    n2 = _face_normal_world(obj, f2)
    if abs(n1.dot(n2)) < NORMAL_DOT_EPS:
        return False
    c1 = _face_center_world(obj, f1)
    c2 = _face_center_world(obj, f2)
    return abs((c2 - c1).dot(n1)) <= PLANE_DIST_EPS


def _edge_is_safe_to_dissolve(obj, edge):
    if len(edge.link_faces) != 2:
        return False

    f1, f2 = edge.link_faces
    if not _faces_are_coplanar(obj, f1, f2):
        return False

    # 保守策略：端点连接边较多时，很可能是洞口/子面/用户画线的语义边，保留。
    for v in edge.verts:
        if len(v.link_edges) >= 4:
            return False

    return True


def cleanup_coplanar_edges(context, obj=None, max_passes=1, verbose=True):
    if obj is None:
        obj = context.active_object

    if not obj or obj.type != 'MESH':
        return False

    try:
        if context.active_object and context.active_object.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')

        me = obj.data
        total = 0

        for _ in range(max(1, max_passes)):
            bm = bmesh.new()
            bm.from_mesh(me)
            bm.verts.ensure_lookup_table()
            bm.edges.ensure_lookup_table()
            bm.faces.ensure_lookup_table()

            try:
                edges = [e for e in bm.edges if _edge_is_safe_to_dissolve(obj, e)]
                if not edges:
                    break

                bmesh.ops.dissolve_edges(
                    bm,
                    edges=edges,
                    use_verts=False,
                    use_face_split=False
                )

                bm.normal_update()
                try:
                    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
                except Exception:
                    pass

                bm.to_mesh(me)
                me.update()
                total += len(edges)

            finally:
                bm.free()

        if verbose:
            print(f"[SU Cleanup] manual coplanar edges dissolved: {total}")

        try:
            bpy.ops.ed.undo_push(message="SU Manual Cleanup Coplanar Edges")
        except Exception:
            pass

        return True

    except Exception as e:
        print(f"[SU Cleanup] failed: {e}")
        return False


class SU_OT_cleanup_coplanar_edges(bpy.types.Operator):
    bl_idname = "su_mode.cleanup_coplanar_edges"
    bl_label = "SU Cleanup Coplanar Edges"
    bl_description = "手动清理安全共面辅助线。注意：可能清理用户画出的共面分割线。"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        ok = cleanup_coplanar_edges(context, obj=context.active_object, max_passes=1, verbose=True)
        return {'FINISHED'} if ok else {'CANCELLED'}


def register():
    bpy.utils.register_class(SU_OT_cleanup_coplanar_edges)


def unregister():
    try:
        bpy.utils.unregister_class(SU_OT_cleanup_coplanar_edges)
    except Exception:
        pass
