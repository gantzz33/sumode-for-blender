# Phase 1.2.3 Fixes

## User-reported fixes

- Added SketchUp-style drag box selection to the Select tool.
- Added `H` hotkey and a Pan tool that lets the left mouse button pan the view.
- Deferred SU workspace creation until Blender has a real UI context, avoiding `_RestrictContext` / `WORKSPACE_OT_add` errors while enabling the add-on.
- Added a compatibility shim for older `sketchup_mode` startup references.
- Improved Push/Pull through-hole bottom topology for triangle/circle/polygon offset holes by using equal-count quad rings instead of tessellation whenever possible.
- Improved inward Push/Pull on ambiguous shell faces so split-face follow-up pushes prefer a local recess path instead of moving a pseudo-shell face and creating unwanted side triangles.

## Notes

The Push/Pull changes are still topology-kernel level improvements, not a final complete SketchUp kernel. They target the three reported regression cases and keep existing public interfaces stable.
