# -*- coding: utf-8 -*-
"""
SU Modeling Mode - transaction safety helpers.

Phase 1 purpose:
- centralize undo push / rollback / resource release patterns;
- provide a safe wrapper for mesh writes inside modal tools;
- avoid swallowing errors during tool development.
"""

import traceback

try:
    import bpy
except Exception:  # Allows syntax/unit tests outside Blender.
    bpy = None


class SUTransaction:
    def __init__(self, name="SU Modeling Operation", use_undo=True, rollback_on_error=True):
        self.name = str(name or "SU Modeling Operation")
        self.use_undo = bool(use_undo)
        self.rollback_on_error = bool(rollback_on_error)
        self._active = False
        self._bmeshes = []
        self.error = None

    def __enter__(self):
        self.begin()
        return self

    def __exit__(self, exc_type, exc_value, exc_tb):
        try:
            if exc_type is None:
                self.commit()
            else:
                self.error = exc_value
                self.rollback(exc_value)
                traceback.print_exception(exc_type, exc_value, exc_tb)
        finally:
            self.free_resources()
        # Return False so Blender/dev console still sees the original error.
        return False

    def begin(self):
        self._active = True
        if bpy is not None and self.use_undo:
            try:
                bpy.ops.ed.undo_push(message=self.name)
            except Exception as exc:
                print(f"[SUTransaction] undo_push skipped: {exc}")
        return self

    def commit(self):
        self._active = False
        return True

    def rollback(self, error=None):
        self._active = False
        if error is not None:
            print(f"[SUTransaction] rollback: {self.name}: {error}")
        if bpy is not None and self.use_undo and self.rollback_on_error:
            try:
                bpy.ops.ed.undo()
            except Exception as exc:
                print(f"[SUTransaction] undo rollback skipped: {exc}")
        return True

    def track_bmesh(self, bm):
        if bm is not None:
            self._bmeshes.append(bm)
        return bm

    def free_resources(self):
        for bm in list(self._bmeshes):
            try:
                bm.free()
            except Exception:
                pass
        self._bmeshes.clear()


def safe_execute(name, callback, *args, **kwargs):
    with SUTransaction(name):
        return callback(*args, **kwargs)


__all__ = ["SUTransaction", "safe_execute"]
