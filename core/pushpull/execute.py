# -*- coding: utf-8 -*-
"""Execution adapter for Push/Pull semantic plans."""

from __future__ import annotations

BACKEND_TOPOLOGY = "TOPOLOGY_KERNEL"
BACKEND_CSG = "CSG_BOOLEAN"
BACKEND_NOOP = "NOOP"


def execute_semantic_plan(context, obj, face_index, distance, normal_world, plan, *, topology_executor=None, csg_executor=None):
    """Execute a plan with optional injected executors.

    This function is small by design: unit tests can inject fake executors, while
    Blender runtime callers pass legacy mesh_ops functions through pushpull_kernel.
    Returns (ok, used_backend).
    """
    if plan is None or not getattr(plan, "is_valid", False):
        return False, BACKEND_NOOP

    first = getattr(plan, "backend", BACKEND_NOOP)
    second = None
    if getattr(plan, "allow_fallback", False):
        second = BACKEND_CSG if first == BACKEND_TOPOLOGY else BACKEND_TOPOLOGY

    executors = {
        BACKEND_TOPOLOGY: topology_executor,
        BACKEND_CSG: csg_executor,
    }

    for backend in (first, second):
        if backend in (None, BACKEND_NOOP):
            continue
        executor = executors.get(backend)
        if executor is None:
            continue
        try:
            ok = bool(executor(context, obj, face_index, distance, normal_world))
        except Exception as exc:
            print(f"[SU PushPull Execute] backend {backend} failed: {exc}")
            ok = False
        if ok:
            return True, backend

    return False, first


__all__ = ["BACKEND_TOPOLOGY", "BACKEND_CSG", "BACKEND_NOOP", "execute_semantic_plan"]
