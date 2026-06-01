# DEV PHASE 1.3.5 - Guide Edge Offset + Log Copy

## Summary

This release continues SU-style modeling workflow improvements after the Move Copy and target snap highlight fixes.

## Changes

### Interaction Log

- Added `su_mode.copy_interaction_log` operator.
- Added a one-click `复制日志` button in the `操作记录 / 调试` panel.
- The operator copies the current JSONL interaction log to Blender's clipboard.
- Large logs are automatically truncated to the last 240,000 characters with a header explaining the truncation.

### Guide Tool

- Added first-stage support for SketchUp-style edge-offset guide creation.
- Clicking a mesh edge snap target (`EDGE_POINT` or `EDGE_MID`) now starts edge-offset mode.
- Dragging away from the edge previews a parallel guide line.
- Typing a numeric distance creates the guide at an exact offset.
- The source edge is highlighted during preview.

## Notes

- This is still an incremental implementation, not the full SketchUp Tape Measure parity layer.
- The edge-offset guide currently focuses on common architectural/top-view usage.
- Future work should improve plane inference for arbitrary 3D edge orientations and add guide points.
