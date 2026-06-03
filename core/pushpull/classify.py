# -*- coding: utf-8 -*-
"""Topology classification for the Push/Pull planner."""

from __future__ import annotations

TOPOLOGY_FREE_SINGLE_FACE = "FREE_SINGLE_FACE"
TOPOLOGY_SHELL_FACE = "SHELL_FACE"
TOPOLOGY_COPLANAR_SUBFACE = "COPLANAR_SUBFACE"
TOPOLOGY_INNER_LOOP = "INNER_LOOP"
TOPOLOGY_UNKNOWN = "UNKNOWN"


def classify_topology_context(face_context):
    if face_context is None:
        return TOPOLOGY_UNKNOWN
    if getattr(face_context, "has_inner_loop", False):
        return TOPOLOGY_INNER_LOOP
    if getattr(face_context, "is_free_single_face", False):
        return TOPOLOGY_FREE_SINGLE_FACE
    if getattr(face_context, "has_coplanar_neighbors", False):
        return TOPOLOGY_COPLANAR_SUBFACE
    if getattr(face_context, "is_shell_face", False):
        return TOPOLOGY_SHELL_FACE
    return TOPOLOGY_UNKNOWN


__all__ = [
    "TOPOLOGY_FREE_SINGLE_FACE",
    "TOPOLOGY_SHELL_FACE",
    "TOPOLOGY_COPLANAR_SUBFACE",
    "TOPOLOGY_INNER_LOOP",
    "TOPOLOGY_UNKNOWN",
    "classify_topology_context",
]
