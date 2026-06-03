# -*- coding: utf-8 -*-
"""Face-context extraction for Push/Pull topology decisions."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, List, Optional, Sequence, Tuple

from .validators import DEFAULT_COPLANAR_DIST, DEFAULT_COPLANAR_DOT


@dataclass
class FaceLoop:
    """A boundary loop representation.

    vertex_indices are BMesh vertex indices when available; points_world are
    serializable tuples so debug logs/tests can inspect them without mathutils.
    """

    vertex_indices: List[int] = field(default_factory=list)
    points_world: List[Tuple[float, float, float]] = field(default_factory=list)

    @property
    def count(self):
        return len(self.vertex_indices) or len(self.points_world)


@dataclass
class FaceContext:
    obj_name: str = ""
    face_index: int = -1
    vertex_count: int = 0
    edge_count: int = 0
    linked_face_count: int = 0
    coplanar_neighbor_count: int = 0
    boundary_edge_count: int = 0
    is_free_single_face: bool = False
    is_shell_face: bool = False
    has_coplanar_neighbors: bool = False
    has_inner_loop: bool = False
    outer_loop: FaceLoop = field(default_factory=FaceLoop)
    inner_loops: List[FaceLoop] = field(default_factory=list)
    center_world: Optional[Tuple[float, float, float]] = None
    normal_world: Optional[Tuple[float, float, float]] = None

    @property
    def is_valid(self):
        return self.face_index >= 0 and self.vertex_count >= 3


def _tuple3(v):
    return (float(v.x), float(v.y), float(v.z))


def _safe_normal(v):
    if v is None or v.length < 1e-12:
        from mathutils import Vector
        return Vector((0, 0, 1))
    return v.normalized()


def _face_center_world(obj, face):
    mw = obj.matrix_world
    return sum((mw @ v.co for v in face.verts), mw @ face.verts[0].co * 0.0) / len(face.verts)


def _face_normal_world(obj, face):
    return _safe_normal(obj.matrix_world.to_3x3() @ face.normal)


def _is_coplanar_world(obj, face_a, face_b, *, dot_threshold=DEFAULT_COPLANAR_DOT, dist_threshold=DEFAULT_COPLANAR_DIST):
    na = _face_normal_world(obj, face_a)
    nb = _face_normal_world(obj, face_b)
    if abs(na.dot(nb)) < dot_threshold:
        return False
    ca = _face_center_world(obj, face_a)
    cb = _face_center_world(obj, face_b)
    return abs((cb - ca).dot(na)) <= dist_threshold


def build_face_context_from_bmesh(obj, bm, face_index):
    """Build a serializable FaceContext from a BMesh face.

    This function assumes bm lookup tables are already valid or can be ensured.
    It does not mutate topology.
    """
    ctx = FaceContext(obj_name=getattr(obj, "name", ""), face_index=int(face_index))
    if obj is None or bm is None or face_index is None:
        return ctx

    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()
    bm.faces.ensure_lookup_table()
    if face_index < 0 or face_index >= len(bm.faces):
        return ctx

    face = bm.faces[face_index]
    ctx.vertex_count = len(face.verts)
    ctx.edge_count = len(face.edges)
    ctx.linked_face_count = sum(max(0, len(e.link_faces) - 1) for e in face.edges)
    ctx.boundary_edge_count = sum(1 for e in face.edges if len(e.link_faces) <= 1)
    ctx.is_free_single_face = all(len(e.link_faces) <= 1 for e in face.edges)

    coplanar = []
    for edge in face.edges:
        for linked in edge.link_faces:
            if linked == face or linked in coplanar:
                continue
            if _is_coplanar_world(obj, face, linked):
                coplanar.append(linked)
    ctx.coplanar_neighbor_count = len(coplanar)
    ctx.has_coplanar_neighbors = ctx.coplanar_neighbor_count > 0
    ctx.is_shell_face = (not ctx.is_free_single_face) and (not ctx.has_coplanar_neighbors)

    try:
        ctx.center_world = _tuple3(_face_center_world(obj, face))
        ctx.normal_world = _tuple3(_face_normal_world(obj, face))
        mw = obj.matrix_world
        ctx.outer_loop = FaceLoop(
            vertex_indices=[int(v.index) for v in face.verts],
            points_world=[_tuple3(mw @ v.co) for v in face.verts],
        )
    except Exception:
        pass

    return ctx
