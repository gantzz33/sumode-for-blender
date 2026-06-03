# su_modeling_mode/core/array_copy.py
# -*- coding: utf-8 -*-
"""SketchUp-style copy/array helpers.

This module intentionally does not expose Blender Array/Mirror modifiers to the
user.  It performs one-shot object copies from a cached source transform delta,
which is closer to SketchUp Move+Copy behavior.
"""

from mathutils import Matrix, Vector

try:
    import bpy
except Exception:  # Allows syntax/unit checks outside Blender.
    bpy = None


def _safe_object_alive(obj):
    if obj is None or bpy is None:
        return False
    try:
        return obj.name in bpy.data.objects
    except Exception:
        return False


def _copy_object_data(obj):
    """Create an independent object copy.

    SketchUp copies ordinary geometry as separate editable geometry.  For Blender
    objects, using data.copy() for copyable datablocks avoids accidental linked
    edits after array creation.  Non-copyable/empty data remains shared/None.
    """
    new_obj = obj.copy()
    try:
        if getattr(obj, "data", None) is not None and hasattr(obj.data, "copy"):
            new_obj.data = obj.data.copy()
    except Exception:
        pass
    return new_obj


def duplicate_objects_with_delta(context, source_objects, original_mats, delta, name_suffix="Copy"):
    """Duplicate source objects and place copies at original + delta.

    Args:
        context: Blender context.
        source_objects: iterable of selected source objects.
        original_mats: dict keyed by object name with original matrix_world.
        delta: mathutils.Vector world translation delta.
        name_suffix: optional display suffix.

    Returns:
        list[bpy.types.Object]: created copies.
    """
    if bpy is None:
        return []

    delta = Vector(delta)
    created = []
    collection = getattr(context, "collection", None) or getattr(context.scene, "collection", None)
    if collection is None:
        return created

    for obj in source_objects:
        if not _safe_object_alive(obj):
            continue
        old = original_mats.get(obj.name)
        if old is None:
            old = obj.matrix_world.copy()
        try:
            new_obj = _copy_object_data(obj)
            new_obj.name = f"{obj.name}_{name_suffix}"
            m = old.copy()
            m.translation = old.translation + delta
            new_obj.matrix_world = m
            collection.objects.link(new_obj)
            created.append(new_obj)
        except Exception as exc:
            print(f"[SU ArrayCopy] duplicate failed for {getattr(obj, 'name', obj)}: {exc}")

    return created


def select_only(context, objects, active=None):
    if bpy is None:
        return
    try:
        bpy.ops.object.select_all(action='DESELECT')
    except Exception:
        pass
    alive = [obj for obj in objects if _safe_object_alive(obj)]
    for obj in alive:
        try:
            obj.select_set(True)
        except Exception:
            pass
    try:
        context.view_layer.objects.active = active or (alive[-1] if alive else None)
    except Exception:
        pass


def make_linear_copies(context, source_objects, original_mats, delta, extra_count, start_index=2):
    """Create SketchUp-style *n/xn extra copies.

    After the first copy already exists at delta*1, *n means "create n more
    copies" at delta*2 ... delta*(n+1).  start_index defaults to 2 for that
    reason.
    """
    try:
        count = int(extra_count)
    except Exception:
        return []
    if count <= 0:
        return []

    all_created = []
    base_delta = Vector(delta)
    for i in range(count):
        factor = start_index + i
        copies = duplicate_objects_with_delta(
            context,
            source_objects,
            original_mats,
            base_delta * factor,
            name_suffix=f"Copy_{factor:02d}",
        )
        all_created.extend(copies)
    return all_created


def make_divide_copies(context, source_objects, original_mats, delta, copy_count):
    """Create SketchUp-style /n distributed copies between original and endpoint.

    The first copy is assumed to already exist at delta.  /n creates a total of
    n copies along the interval, including that endpoint copy.  Therefore this
    helper adds only the intermediate copies at delta*(1/n) ... delta*((n-1)/n).
    """
    try:
        count = int(copy_count)
    except Exception:
        return []
    if count <= 1:
        return []

    all_created = []
    base_delta = Vector(delta)
    for i in range(1, count):
        factor = float(i) / float(count)
        copies = duplicate_objects_with_delta(
            context,
            source_objects,
            original_mats,
            base_delta * factor,
            name_suffix=f"Div_{i:02d}_of_{count:02d}",
        )
        all_created.extend(copies)
    return all_created


def reflection_matrix(point, normal):
    """Return a world-space reflection matrix for a plane.

    Plane definition: passes through point with the given normal.  Mirroring
    across a plane whose normal is X is equivalent to SketchUp's red-direction
    flip: coordinates are inverted along the red axis around the selection
    center.
    """
    p = Vector(point)
    n = Vector(normal)
    if n.length <= 1e-9:
        n = Vector((1.0, 0.0, 0.0))
    n.normalize()

    # Linear part: I - 2 n n^T
    r = Matrix.Identity(4)
    r[0][0] = 1.0 - 2.0 * n.x * n.x
    r[0][1] = -2.0 * n.x * n.y
    r[0][2] = -2.0 * n.x * n.z
    r[1][0] = -2.0 * n.y * n.x
    r[1][1] = 1.0 - 2.0 * n.y * n.y
    r[1][2] = -2.0 * n.y * n.z
    r[2][0] = -2.0 * n.z * n.x
    r[2][1] = -2.0 * n.z * n.y
    r[2][2] = 1.0 - 2.0 * n.z * n.z

    return Matrix.Translation(p) @ r @ Matrix.Translation(-p)


def reflect_objects(context, source_objects, pivot, normal, copy=False):
    """Reflect selected objects once, optionally keeping originals."""
    if bpy is None:
        return []

    source_objects = [obj for obj in source_objects if _safe_object_alive(obj)]
    if not source_objects:
        return []

    objects_to_transform = source_objects
    if copy:
        original_mats = {obj.name: obj.matrix_world.copy() for obj in source_objects}
        objects_to_transform = duplicate_objects_with_delta(context, source_objects, original_mats, Vector((0, 0, 0)), name_suffix="Flip")

    rm = reflection_matrix(pivot, normal)
    for obj in objects_to_transform:
        try:
            obj.matrix_world = rm @ obj.matrix_world
        except Exception as exc:
            print(f"[SU ArrayCopy] reflect failed for {getattr(obj, 'name', obj)}: {exc}")

    try:
        bpy.ops.ed.undo_push(message="SU Flip Copy" if copy else "SU Flip")
    except Exception:
        pass

    if copy:
        select_only(context, objects_to_transform)
    return objects_to_transform
