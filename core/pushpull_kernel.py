# -*- coding: utf-8 -*-
"""
SU Modeling Mode - Push/Pull topology kernel boundary.

v1.2.2 goal:
- introduce an explicit execution-plan layer between pushpull_intent.py and
  concrete mesh backends;
- make topology-first cases visible and testable;
- keep the modal tool thin, so future fixes can target semantic paths instead
  of adding more branches inside pushpull_tool.py.

This module is intentionally split into two parts:
1. Pure planning helpers that can be unit-tested outside Blender;
2. Blender-backed execution helpers imported lazily at runtime.

It is not the final SketchUp-grade geometry kernel yet. It is the stable
boundary where the next implementation work should happen.
"""

from dataclasses import dataclass

from .pushpull_intent import (
    PUSH_PULL_EXTRUDE_OUTWARD,
    PUSH_PULL_CUT_INWARD,
    PUSH_PULL_THROUGH_HOLE,
    PUSH_PULL_REFERENCE_ALIGN,
    PUSH_PULL_NOOP,
)
from .pushpull.classify import (
    TOPOLOGY_FREE_SINGLE_FACE,
    TOPOLOGY_SHELL_FACE,
    TOPOLOGY_COPLANAR_SUBFACE,
    TOPOLOGY_INNER_LOOP,
    TOPOLOGY_UNKNOWN,
    classify_topology_context,
)
from .pushpull.execute import (
    BACKEND_TOPOLOGY,
    BACKEND_CSG,
    BACKEND_NOOP,
    execute_semantic_plan,
)
from .pushpull.face_context import build_face_context_from_bmesh


@dataclass
class PushPullTopologyInfo:
    """Small, serializable face-context description.

    The final geometry kernel should enrich this with boundary loops, coplanar
    neighbor ids, face plane, and back-face candidates. Phase 1.2.1 only needs
    enough information to route operations consistently.
    """

    kind: str = TOPOLOGY_UNKNOWN
    face_vertex_count: int = 0
    has_coplanar_neighbors: bool = False
    is_shell_face: bool = False
    is_free_single_face: bool = False
    has_inner_loop: bool = False
    is_planar_sheet: bool = False
    # v1.5.14: exposed shell faces that have only side-panel neighbours can
    # safely use the SketchUp-style face-translation path in both directions.
    # This fixes the split-cube order where the upper half is pushed inward
    # first and the lower half is then pulled outward.  Boolean union was
    # leaving the ghost/twisted faces reported in the Blender screenshot.
    can_translate_shell_along_normal: bool = False
    has_complex_adjacent_topology: bool = False
    # v1.5.20: after an inward-first split-side edit, Blender can report the
    # lower exposed panel with an inward-facing normal.  The user still drags it
    # outward, but the signed distance becomes negative and the router used to
    # treat it as an inward shell translation.  Track this so the mirrored model
    # 2 case can reuse the same stable release CSG route as model 1.
    face_normal_points_inward: bool = False


@dataclass
class PushPullExecutionPlan:
    mode: str = PUSH_PULL_NOOP
    backend: str = BACKEND_NOOP
    allow_fallback: bool = False
    reason: str = ""

    @property
    def is_valid(self):
        return self.backend != BACKEND_NOOP and self.mode != PUSH_PULL_NOOP


def normalize_topology_kind(topology_info=None):
    if topology_info is None:
        return TOPOLOGY_UNKNOWN
    if isinstance(topology_info, str):
        return topology_info
    return getattr(topology_info, "kind", TOPOLOGY_UNKNOWN) or TOPOLOGY_UNKNOWN


def select_execution_plan(intent, topology_info=None):
    """Choose the backend for a classified Push/Pull intent.

    This function is deliberately pure and conservative.
    """
    if intent is None or not getattr(intent, "is_valid", False):
        return PushPullExecutionPlan(
            mode=PUSH_PULL_NOOP,
            backend=BACKEND_NOOP,
            allow_fallback=False,
            reason="invalid/no-op intent",
        )

    kind = normalize_topology_kind(topology_info)
    mode = intent.mode

    if mode == PUSH_PULL_THROUGH_HOLE:
        return PushPullExecutionPlan(
            mode=mode,
            backend=BACKEND_TOPOLOGY,
            allow_fallback=False,
            reason="through-hole requires topology-aware opening",
        )

    if mode == PUSH_PULL_CUT_INWARD:
        if kind == TOPOLOGY_FREE_SINGLE_FACE:
            return PushPullExecutionPlan(
                mode=mode,
                backend=BACKEND_TOPOLOGY,
                allow_fallback=True,
                reason="free single face inward push uses topology prism path; CSG has no solid to subtract from",
            )
        # v1.5.16: a split/copanar subface pushed inward should be treated as
        # a local SU recess, not as a Boolean difference.  The inward-first
        # split-cube sequence showed that CSG can leave a slightly skewed
        # internal repair topology; the following outward lower-face push then
        # inherits those diagonals.  A topology face-region recess keeps the
        # initial split rectangular and gives the second push clean neighbours.
        if kind == TOPOLOGY_COPLANAR_SUBFACE:
            return PushPullExecutionPlan(
                mode=mode,
                backend=BACKEND_TOPOLOGY,
                allow_fallback=True,
                reason=(
                    "split/coplanar inward push uses SU local topology recess; "
                    "avoids CSG repair diagonals in inward-first split sequences"
                ),
            )
        # v1.2.28: after the first lower-half outward push succeeds via the
        # restored v1.0 CSG path, the remaining upper rectangle is a clean shell
        # face.  A shallow inward push on that shell face should behave like
        # SketchUp face translation, not like a Boolean difference, otherwise it
        # creates a recessed/tunnel-style cut and many unnecessary faces.
        # Through-hole is still handled above; non-shell inward cuts keep the
        # proven CSG backend.
        if kind == TOPOLOGY_SHELL_FACE:
            # v1.5.20: mirrored split-side model 2 reaches this branch with a
            # negative distance because the lower exposed face normal is flipped
            # inward after the first upper recess.  Geometrically this is the
            # same outward-pull problem as model 1's first step, so use the
            # restored release CSG route instead of the inward translation path.
            if (
                getattr(topology_info, "face_normal_points_inward", False)
                and getattr(topology_info, "has_complex_adjacent_topology", False)
            ):
                return PushPullExecutionPlan(
                    mode=mode,
                    backend=BACKEND_CSG,
                    allow_fallback=True,
                    reason=(
                        "inward-signed shell push has flipped face normal; "
                        "treat as mirrored outward split pull and use restored release CSG route"
                    ),
                )
            return PushPullExecutionPlan(
                mode=mode,
                backend=BACKEND_TOPOLOGY,
                allow_fallback=True,
                reason="shell-face inward push uses SU face-translation topology path; non-shell cuts keep CSG",
            )
        return PushPullExecutionPlan(
            mode=mode,
            backend=BACKEND_CSG,
            allow_fallback=True,
            reason="ordinary inward push uses restored v1.0 CSG boolean backend; through-hole stays topology",
        )

    if mode in {PUSH_PULL_EXTRUDE_OUTWARD, PUSH_PULL_REFERENCE_ALIGN}:
        if kind == TOPOLOGY_FREE_SINGLE_FACE:
            return PushPullExecutionPlan(
                mode=mode,
                backend=BACKEND_TOPOLOGY,
                allow_fallback=True,
                reason="free single face uses topology prism path first",
            )
        if kind == TOPOLOGY_COPLANAR_SUBFACE and getattr(topology_info, "is_planar_sheet", False):
            return PushPullExecutionPlan(
                mode=mode,
                backend=BACKEND_TOPOLOGY,
                allow_fallback=True,
                reason="flat coplanar subface/offset island uses topology prism path; CSG remains fallback only",
            )
        if kind == TOPOLOGY_INNER_LOOP:
            return PushPullExecutionPlan(
                mode=mode,
                backend=BACKEND_TOPOLOGY,
                allow_fallback=True,
                reason="inner-loop/offset ring uses SU topology region path",
            )
        if kind == TOPOLOGY_COPLANAR_SUBFACE:
            return PushPullExecutionPlan(
                mode=mode,
                backend=BACKEND_CSG,
                allow_fallback=True,
                reason=(
                    "solid split/coplanar outward push uses restored release CSG route "
                    "to avoid default topology start-seam artifacts"
                ),
            )
        if kind == TOPOLOGY_SHELL_FACE:
            # v1.5.18: model 2 in the inward-first split-side sequence reaches
            # this branch after the upper half has already been recessed.  The
            # lower half is now exposed as a shell face, but the surrounding
            # topology is complex enough that direct vertex translation is not
            # safe. Boolean/native region extrusion also leaves a start-cap or
            # repair panel visible. Route complex shell outward pushes to the
            # topology backend; mesh_ops now uses the SU stretch builder for
            # this exact pattern.
            if getattr(topology_info, "has_complex_adjacent_topology", False):
                return PushPullExecutionPlan(
                    mode=mode,
                    backend=BACKEND_TOPOLOGY,
                    allow_fallback=True,
                    reason=(
                        "complex shell outward push uses SU stretch topology; "
                        "avoids Boolean/native-extrude start-cap artifacts in inward-first split sequences"
                    ),
                )
            if getattr(topology_info, "can_translate_shell_along_normal", False):
                return PushPullExecutionPlan(
                    mode=mode,
                    backend=BACKEND_TOPOLOGY,
                    allow_fallback=True,
                    reason=(
                        "exposed shell face outward push uses SU face-translation topology path; "
                        "Boolean fallback remains available"
                    ),
                )
            return PushPullExecutionPlan(
                mode=mode,
                backend=BACKEND_CSG,
                allow_fallback=True,
                reason=(
                    "simple shell outward push cannot be safely translated; using restored release CSG route"
                ),
            )
        return PushPullExecutionPlan(
            mode=mode,
            backend=BACKEND_CSG,
            allow_fallback=True,
            reason="outward extrusion without topology context uses CSG",
        )

    return PushPullExecutionPlan(
        mode=mode,
        backend=BACKEND_CSG,
        allow_fallback=True,
        reason="default safe CSG route",
    )



def _tuple_to_vector(value, fallback=None):
    try:
        from mathutils import Vector
        v = Vector(value)
        if v.length > 1e-12:
            return v.normalized()
    except Exception:
        pass
    return fallback


def _linked_face_stays_planar_after_selected_move(obj, selected_face, linked_face, normal_world, distance):
    """Dry-run the SU shell-face move against one neighbouring side face.

    The second model in the user's split-cube sequence fails when an outward
    shell-face pull is routed to Boolean after a prior inward cut.  SU instead
    moves the exposed face and stretches the neighbouring side panels.  This
    check keeps that path only when each neighbour remains planar after the
    selected boundary vertices are moved along the push normal.
    """
    if obj is None or selected_face is None or linked_face is None:
        return False
    try:
        selected = set(selected_face.verts)
        dist = float(distance) if distance is not None else 1.0
        if abs(dist) < 1e-9:
            dist = 1.0
        offset_local = obj.matrix_world.inverted().to_3x3() @ (normal_world * dist)
        pts = [(v.co + offset_local) if v in selected else v.co.copy() for v in linked_face.verts]
    except Exception:
        return False

    if len(pts) <= 3:
        return True

    p0 = pts[0]
    plane_n = None
    for i in range(1, len(pts) - 1):
        n = (pts[i] - p0).cross(pts[i + 1] - p0)
        if n.length > 1e-9:
            plane_n = n.normalized()
            break
    if plane_n is None:
        return False

    max_span = 0.0
    for p in pts:
        max_span = max(max_span, (p - p0).length)
    tol = max(0.002, max_span * 0.0025)
    for p in pts:
        if abs((p - p0).dot(plane_n)) > tol:
            return False
    return True


def _shell_face_translation_flags(obj, face, normal_world=None, distance=1.0):
    """Return (can_translate, has_complex_adjacent_topology) for a shell face."""
    if obj is None or face is None or not getattr(face, "is_valid", False):
        return False, False
    try:
        from mathutils import Vector
        n = _tuple_to_vector(normal_world, None)
        if n is None:
            n = (obj.matrix_world.to_3x3() @ face.normal).normalized()
    except Exception:
        return False, False

    complex_adjacent = False
    for edge in face.edges:
        linked = [f for f in edge.link_faces if f is not face and getattr(f, "is_valid", False)]
        if len(linked) != 1:
            return False, True
        lf = linked[0]
        if len(lf.verts) != 4:
            complex_adjacent = True
        try:
            fn = (obj.matrix_world.to_3x3() @ lf.normal).normalized()
        except Exception:
            return False, complex_adjacent
        # Side panels must be close to perpendicular to the push direction.
        if abs(fn.dot(n)) > 0.12:
            return False, complex_adjacent
        if not _linked_face_stays_planar_after_selected_move(obj, face, lf, n, distance):
            return False, True
    return True, complex_adjacent



def _face_normal_points_inward_by_bounds(obj, face, normal_world=None):
    """Best-effort test for an exposed panel whose normal is flipped inward.

    Blender face normals can flip after local topology rebuilds.  In the
    inward-first split-cube sequence the lower panel is geometrically on the
    outside of the box but reports the opposite normal.  A negative distance
    along that flipped normal is therefore an outward pull, not an inward cut.
    """
    if obj is None or face is None or not getattr(face, "is_valid", False):
        return False
    try:
        from mathutils import Vector
        n = _tuple_to_vector(normal_world, None)
        if n is None:
            n = (obj.matrix_world.to_3x3() @ face.normal).normalized()
        center = obj.matrix_world @ face.calc_center_median()
        corners = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
        if not corners:
            return False
        bbox_center = sum(corners, Vector((0, 0, 0))) / len(corners)
        outward_hint = center - bbox_center
        if outward_hint.length < 1e-9:
            return False
        axis_score = abs(outward_hint.normalized().dot(n))
        if axis_score < 0.35:
            return False
        return outward_hint.dot(n) < -0.002
    except Exception:
        return False

def analyze_face_topology(context, obj, face_index, normal_world=None):
    """Best-effort Blender-backed topology context detection.

    v1.2.2 delegates BMesh inspection to core.pushpull.face_context, then
    converts the richer FaceContext back to the legacy PushPullTopologyInfo used
    by existing tests and routers.
    """
    if not obj or getattr(obj, "type", None) != "MESH" or face_index is None or face_index < 0:
        return PushPullTopologyInfo()

    try:
        import bmesh

        bm = bmesh.new()
        try:
            bm.from_mesh(obj.data)
            face_context = build_face_context_from_bmesh(obj, bm, face_index)
            kind = classify_topology_context(face_context)
            is_planar_sheet = False
            try:
                from mathutils import Vector
                n_tuple = face_context.normal_world or (0.0, 0.0, 1.0)
                n = Vector(n_tuple)
                if n.length > 1e-9:
                    n.normalize()
                    mw = obj.matrix_world
                    vals = [(mw @ v.co).dot(n) for v in bm.verts]
                    if vals:
                        is_planar_sheet = (max(vals) - min(vals)) <= 0.002
            except Exception:
                is_planar_sheet = False

            can_translate_shell = False
            has_complex_adjacent = False
            face_normal_points_inward = False
            try:
                if kind == TOPOLOGY_SHELL_FACE and 0 <= face_index < len(bm.faces):
                    face = bm.faces[face_index]
                    n_for_face = normal_world or face_context.normal_world
                    can_translate_shell, has_complex_adjacent = _shell_face_translation_flags(
                        obj, face, n_for_face, distance=1.0
                    )
                    face_normal_points_inward = _face_normal_points_inward_by_bounds(obj, face, n_for_face)
            except Exception:
                can_translate_shell = False
                has_complex_adjacent = False
                face_normal_points_inward = False

            return PushPullTopologyInfo(
                kind=kind,
                face_vertex_count=face_context.vertex_count,
                has_coplanar_neighbors=face_context.has_coplanar_neighbors,
                is_shell_face=face_context.is_shell_face,
                is_free_single_face=face_context.is_free_single_face,
                has_inner_loop=face_context.has_inner_loop,
                is_planar_sheet=is_planar_sheet,
                can_translate_shell_along_normal=can_translate_shell,
                has_complex_adjacent_topology=has_complex_adjacent,
                face_normal_points_inward=face_normal_points_inward,
            )
        finally:
            try:
                bm.free()
            except Exception:
                pass
    except Exception as exc:
        print(f"[SU PushPull Kernel] topology analysis failed: {exc}")
        return PushPullTopologyInfo()


def _execute_topology_backend(context, obj, face_index, distance, normal_world, *, ctrl_copy=False):
    from .mesh_ops import push_pull_face as legacy_push_pull_face
    try:
        return legacy_push_pull_face(context, obj, face_index, distance, normal_world, ctrl_copy=ctrl_copy)
    except TypeError:
        return legacy_push_pull_face(context, obj, face_index, distance, normal_world)


def _execute_csg_backend(context, obj, face_index, distance, normal_world):
    from .mesh_ops_pushpull_safe import push_pull_face as csg_push_pull_face
    return csg_push_pull_face(context, obj, face_index, distance, normal_world)


def execute_plan(context, obj, face_index, distance, normal_world, plan, *, ctrl_copy=False):
    """Execute a previously selected Push/Pull plan.

    Returns (ok, used_backend). The actual execution/fallback loop lives in
    core.pushpull.execute so tests can validate routing without Blender.
    """
    def topology_executor(ctx, ob, fidx, dist, nw):
        return _execute_topology_backend(ctx, ob, fidx, dist, nw, ctrl_copy=ctrl_copy)

    return execute_semantic_plan(
        context,
        obj,
        face_index,
        distance,
        normal_world,
        plan,
        topology_executor=topology_executor,
        csg_executor=_execute_csg_backend,
    )


__all__ = [
    "BACKEND_TOPOLOGY",
    "BACKEND_CSG",
    "BACKEND_NOOP",
    "TOPOLOGY_FREE_SINGLE_FACE",
    "TOPOLOGY_SHELL_FACE",
    "TOPOLOGY_COPLANAR_SUBFACE",
    "TOPOLOGY_INNER_LOOP",
    "TOPOLOGY_UNKNOWN",
    "PushPullTopologyInfo",
    "PushPullExecutionPlan",
    "normalize_topology_kind",
    "select_execution_plan",
    "analyze_face_topology",
    "execute_plan",
]
