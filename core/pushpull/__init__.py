# -*- coding: utf-8 -*-
"""
SU Modeling Mode - Push/Pull topology package.

This package contains the phase-1.2.x semantic boundary for SketchUp-like
Push/Pull.  Modules in here are intentionally small and mostly Blender-light so
we can unit-test planning/topology decisions outside Blender, then call the
existing Blender-backed mesh backends only at the edge.
"""

from .validators import MIN_DISTANCE, validate_distance, is_effective_distance
from .face_context import FaceContext, FaceLoop, build_face_context_from_bmesh
from .classify import classify_topology_context
from .execute import execute_semantic_plan

__all__ = [
    "MIN_DISTANCE",
    "validate_distance",
    "is_effective_distance",
    "FaceContext",
    "FaceLoop",
    "build_face_context_from_bmesh",
    "classify_topology_context",
    "execute_semantic_plan",
]
