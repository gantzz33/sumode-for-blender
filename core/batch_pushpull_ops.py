# su_modeling_mode/core/batch_pushpull_ops.py
# -*- coding: utf-8 -*-
"""Batch Push/Pull execution backend.

This backend is intentionally not imported during add-on startup.  The batch
tool loads it lazily, so normal Push/Pull registration and activation stay on
the no-batch baseline path.
"""

import bpy
import bmesh


EPS = 1.0e-7
MIN_DISTANCE = 1.0e-6


def _safe_normal(vec):
    n = vec.copy()
    try:
        if n.length > EPS:
            n.normalize()
            return n
    except Exception:
        pass
    return n


def _safe_undo_push(message):
    try:
        bpy.ops.ed.undo_push(message=message)
    except Exception:
        pass


def _face_world_normal(obj, face):
    try:
        return _safe_normal(obj.matrix_world.to_3x3() @ face.normal)
    except Exception:
        return _safe_normal(face.normal)


def _normal_key(normal_world):
    normal = _safe_normal(normal_world)
    return (round(float(normal.x), 4), round(float(normal.y), 4), round(float(normal.z), 4))


def _is_free_single_face(face):
    try:
        return all(len(edge.link_faces) <= 1 for edge in face.edges)
    except Exception:
        return False


def _extrude_group(obj, bm, faces, distance, normal_world, preserve_start):
    valid_faces = [face for face in faces if face and face.is_valid and len(face.verts) >= 3]
    if not valid_faces:
        return False

    geom = []
    seen = set()
    for face in valid_faces:
        for item in [face] + list(face.edges) + list(face.verts):
            if item not in seen:
                geom.append(item)
                seen.add(item)

    offset_local = obj.matrix_world.inverted().to_3x3() @ (_safe_normal(normal_world) * distance)
    result = bmesh.ops.extrude_face_region(bm, geom=geom)
    new_verts = [item for item in result.get("geom", []) if isinstance(item, bmesh.types.BMVert)]
    if not new_verts:
        return False

    bmesh.ops.translate(bm, vec=offset_local, verts=new_verts)

    if not preserve_start:
        for face in valid_faces:
            if not face.is_valid:
                continue
            try:
                bm.faces.remove(face)
            except Exception:
                pass
    return True


def push_pull_faces_batch(context, items, distance, normal_world, *, ctrl_copy=False, per_face_normals=True):
    """Push/pull selected faces without calling the normal Push/Pull backend."""
    if abs(distance) < MIN_DISTANCE:
        return True
    if not items:
        return False

    ok_any = False
    fallback_world = _safe_normal(normal_world)

    for obj, face_indices in items:
        if not obj or getattr(obj, "type", None) != "MESH":
            continue
        face_indices = sorted({int(index) for index in (face_indices or []) if int(index) >= 0})
        if not face_indices:
            continue

        mesh = obj.data
        bm = None
        try:
            use_edit_bmesh = bool(getattr(obj, "mode", "") == "EDIT")
        except Exception:
            use_edit_bmesh = False

        try:
            if use_edit_bmesh:
                bm = bmesh.from_edit_mesh(mesh)
            else:
                bm = bmesh.new()
                bm.from_mesh(mesh)

            bm.verts.ensure_lookup_table()
            bm.edges.ensure_lookup_table()
            bm.faces.ensure_lookup_table()

            faces = [bm.faces[index] for index in face_indices if index < len(bm.faces) and bm.faces[index].is_valid]
            faces = [face for face in faces if len(face.verts) >= 3]
            if not faces:
                continue

            preserve_start = bool(ctrl_copy)
            if not preserve_start:
                try:
                    preserve_start = all(_is_free_single_face(face) for face in faces)
                except Exception:
                    preserve_start = False

            groups = {}
            if per_face_normals:
                for face in faces:
                    n_world = _face_world_normal(obj, face)
                    if n_world.length < EPS:
                        n_world = fallback_world
                    groups.setdefault(_normal_key(n_world), [n_world, []])[1].append(face)
            else:
                groups[_normal_key(fallback_world)] = [fallback_world, faces]

            changed = False
            for n_world, group_faces in sorted(groups.values(), key=lambda pair: len(pair[1]), reverse=True):
                group_faces = [face for face in group_faces if face and face.is_valid]
                if group_faces and _extrude_group(obj, bm, group_faces, distance, n_world, preserve_start):
                    changed = True

            if not changed:
                continue

            try:
                bm.normal_update()
                bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
            except Exception:
                pass

            if use_edit_bmesh:
                bmesh.update_edit_mesh(mesh, loop_triangles=True, destructive=True)
            else:
                bm.to_mesh(mesh)
                mesh.update()

            ok_any = True
            mode = "per-face normals" if per_face_normals else "active normal"
            print(f"[SU Batch PushPull] obj={obj.name} faces={len(face_indices)} distance={distance:.6f} mode={mode} ctrl_copy={bool(ctrl_copy)}")
        except Exception as exc:
            print(f"[SU Batch PushPull] failed on {getattr(obj, 'name', '')}: {exc}")
        finally:
            if bm is not None and not use_edit_bmesh:
                try:
                    bm.free()
                except Exception:
                    pass

    if ok_any:
        _safe_undo_push("SU Batch PushPull")
    return ok_any


__all__ = ["push_pull_faces_batch"]
