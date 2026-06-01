# DEV PHASE 1.4.7 - Guide Perspective Snap Fix

## Goal
Improve SketchUp-style guide Move snapping after field logs showed that reference lines were detected, but the picked guide point could be far away from the cursor when the view was zoomed out or in perspective.

## Key Fix
Older Move guide snapping projected the guide start/end to screen and used the screen-space interpolation value to interpolate the 3D guide endpoints. In perspective views this is not a valid mapping, especially for very long guide lines, and can produce huge world deltas.

This version adds a perspective-correct helper that computes the closest approach between the mouse ray and the actual 3D guide segment. The point on the guide is then projected back to screen only for distance testing.

## Updated Areas
- `tools/move_tool.py`
  - Added `_ray_from_mouse_xy()`.
  - Added `_closest_point_on_world_segment()`.
  - Added `_closest_point_on_guide_from_mouse()`.
  - Updated selected guide base-point acquisition to use the mouse ray/3D guide closest point.
  - Updated guide-under-mouse snapping to use the same perspective-correct guide point.
  - Updated moving-geometry-to-guide inference to use world closest points instead of screen interpolation.

## Expected Behavior
- Selecting a reference line and starting Move should pick the point on the guide that is actually under the cursor.
- Moving a guide to a cube vertex/midpoint should no longer jump by hundreds of units in far/perspective views.
- Moving geometry toward a guide should use the real nearest point on the guide instead of a screen-interpolated point.
