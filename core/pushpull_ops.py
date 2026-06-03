# -*- coding: utf-8 -*-
"""
SU Modeling Mode - Push/Pull operation router.

v1.2.1 routes every operation through:
1. pushpull_intent.py      -> user intent classification;
2. pushpull_kernel.py      -> topology/context-aware execution plan;
3. concrete mesh backends  -> existing V12 topology or CSG implementation.

The modal tool should not decide geometry strategy directly.
"""

try:
    import bpy
except Exception:  # Enables partial import in headless tests without Blender.
    bpy = None

from .pushpull_intent import classify_pushpull_intent, PUSH_PULL_THROUGH_HOLE, PUSH_PULL_NOOP
from .pushpull_kernel import (
    analyze_face_topology,
    select_execution_plan,
    execute_plan,
    BACKEND_TOPOLOGY,
    BACKEND_CSG,
    PushPullExecutionPlan,
)


def execute_pushpull(
    context,
    obj,
    face_index,
    distance,
    normal_world,
    *,
    through_distance=None,
    sticky_through=False,
    has_reference_snap=False,
    reference_distance=None,
    ctrl_copy=False,
):
    """Execute Push/Pull using explicit semantic intent and execution plan.

    Returns (ok, intent). The caller may use intent for HUD/debug logging.
    """
    intent = classify_pushpull_intent(
        distance,
        through_distance=through_distance,
        sticky_through=sticky_through,
        has_reference_snap=has_reference_snap,
        reference_distance=reference_distance,
    )

    if not intent.is_valid:
        return False, intent

    topology_info = analyze_face_topology(context, obj, face_index, normal_world)
    plan = select_execution_plan(intent, topology_info)

    # SketchUp Ctrl Push/Pull semantics: Ctrl means “create a new start
    # face/segment” instead of the default SU behavior that merges/stretchs
    # adjacent faces and hides the start seam.  The restored v1.0 CSG route is
    # excellent for default split-face Push/Pull because it removes the start
    # seam, but Ctrl deliberately wants that seam, so force the topology prism
    # route for non-through operations.  Through-hole remains topology above.
    if ctrl_copy and getattr(intent, "mode", PUSH_PULL_NOOP) != PUSH_PULL_THROUGH_HOLE and getattr(plan, "is_valid", False):
        plan = PushPullExecutionPlan(
            mode=intent.mode,
            backend=BACKEND_TOPOLOGY,
            allow_fallback=True,
            reason="Ctrl Push/Pull copy mode preserves start face/seam via topology prism path",
        )

    # Attach debug-only routing details to the intent object.  The dataclass is
    # intentionally small for tests, but Python allows dynamic attributes for diagnostics.
    try:
        intent.topology_kind = getattr(topology_info, "kind", "")
        intent.can_translate_shell_along_normal = bool(getattr(topology_info, "can_translate_shell_along_normal", False))
        intent.has_complex_adjacent_topology = bool(getattr(topology_info, "has_complex_adjacent_topology", False))
        intent.face_normal_points_inward = bool(getattr(topology_info, "face_normal_points_inward", False))
        intent.planned_backend = getattr(plan, "backend", "")
        intent.plan_reason = getattr(plan, "reason", "")
        intent.ctrl_copy = bool(ctrl_copy)
    except Exception:
        pass

    # v1.5.22: mirrored split-side Push/Pull normalization, topology edition.
    #
    # The v1.5.21 attempt normalized the vector but still sent the operation to
    # the restored CSG backend.  The logs show that this did convert the signed
    # operation into (+distance, outward normal), but the selected face after the
    # previous recess can have a repaired/over-detailed footprint.  Feeding that
    # footprint into a boolean prism creates the exaggerated diagonal panels in
    # model 2.  SketchUp's visible behavior here is local face Push/Pull: the
    # lower face is pulled out as a rectangular region while the upper recess is
    # left untouched.  So the mirrored case must reuse the *topology* region
    # extrusion path with a normalized outward vector and no CSG fallback.
    exec_distance = intent.distance
    exec_normal_world = normal_world
    mirrored_split_outward = (
        getattr(intent, "mode", None) != PUSH_PULL_THROUGH_HOLE
        and getattr(topology_info, "face_normal_points_inward", False)
        and getattr(topology_info, "has_complex_adjacent_topology", False)
        and intent.distance < 0
    )
    if mirrored_split_outward:
        try:
            from mathutils import Vector
            exec_distance = abs(float(intent.distance))
            exec_normal_world = -Vector(normal_world)
            plan = PushPullExecutionPlan(
                mode=intent.mode,
                backend=BACKEND_TOPOLOGY,
                allow_fallback=False,
                reason=(
                    "mirrored split-side outward pull uses normalized topology "
                    "region extrusion; CSG prism is avoided because repaired "
                    "face footprints create exaggerated diagonal panels"
                ),
            )
            intent.planned_backend = getattr(plan, "backend", "")
            intent.plan_reason = getattr(plan, "reason", "")
            intent.mirrored_split_outward = True
            intent.execution_distance = exec_distance
            intent.execution_normal_world = tuple(round(float(c), 6) for c in exec_normal_world)
        except Exception:
            exec_distance = intent.distance
            exec_normal_world = normal_world
            try:
                intent.mirrored_split_outward = False
            except Exception:
                pass

    ok, used_backend = execute_plan(
        context,
        obj,
        face_index,
        exec_distance,
        exec_normal_world,
        plan,
        ctrl_copy=bool(ctrl_copy),
    )

    try:
        intent.used_backend = used_backend
    except Exception:
        pass

    if ok and bpy is not None and used_backend != BACKEND_TOPOLOGY:
        try:
            bpy.ops.ed.undo_push(message="SU PushPull")
        except Exception as exc:
            print(f"[SU PushPull Router] undo_push failed: {exc}")

    if ok:
        print(
            f"[SU PushPull Router] mode={intent.mode} "
            f"backend={used_backend} topo={topology_info.kind} reason={plan.reason}"
        )

    return ok, intent


__all__ = ["execute_pushpull"]
