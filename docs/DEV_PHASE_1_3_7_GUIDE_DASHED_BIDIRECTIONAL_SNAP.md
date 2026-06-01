# DEV PHASE 1.3.7 - Dashed Guides + Bidirectional Guide Snapping

## Goal

Improve SketchUp-style guide behavior:

- Objects/groups moved by Move Tool can snap to SU guide lines.
- Selected guide lines moved by Move Tool can snap to mesh geometry special points.
- Guide lines display as dashed helper entities instead of solid modeling edges.
- Guide snapping follows the visible transformed guide position after guide objects are moved.

## Implementation

### core/guides.py

- Rebuilt guide curves as multiple short POLY splines to create a dashed viewport display.
- Stored guide start/end as object-local custom properties.
- `guide_line_points()` now returns `obj.matrix_world @ local_endpoint`, so snapping follows object transforms.
- Added `refresh_all_guide_visuals()` and operator `su_mode.refresh_guide_visuals` to convert existing guides to dashed display.

### core/snap_engine.py

- Guide objects are skipped in normal Curve candidate collection.
- Guide snapping is handled only through explicit guide candidates:
  - guide endpoints
  - closest point on guide line
- This avoids every dashed segment endpoint becoming a normal curve snap point.

### tools/guide_tool.py

- Guide preview now draws a dashed guide line.
- HUD text indicates dashed guide mode.

### mode_manager.py

- Added a "刷新虚线" button in Guide Management.
- Updated guide help text to clarify bidirectional snapping.

## Notes

Moving a guide line is handled by the existing Move Tool because guide lines are selectable Curve objects. During target picking, Move Tool already filters the moving selection out of snap candidates, so the selected guide does not snap to itself and can snap to model geometry instead.
