# DEV PHASE 1.4.4 - Guide Color + Bidirectional Snap Fix

## Goals

- Fix guide color customization so it affects completed guide lines, not only the creation preview.
- Improve guide movement snapping: selected guide lines can use their endpoints/midpoint/picked line point as moving anchors and snap those anchors to geometry.
- Improve object/group movement snapping to guides by using a wider SU-style source-anchor inference path.

## Changes

### Guide completed color

Completed guide curves can be shown as black by Blender solid/wire viewport modes even when material/object colors are set.
To make user-selected color reliable, completed guides now also render through a global POST_VIEW overlay using the configured guide color.
The underlying Curve remains lightweight/selectable and hidden from render.

### Guide move snapping

Move Tool source-anchor collection now includes guide endpoints, guide midpoint, and the picked guide point when the moving selection contains guide objects.
Normal Move now allows source-anchor snapping to target geometry when moving guide objects.

### Object/group to guide snapping

The source-anchor-to-guide inference radius was widened for guide targets to make vertices/midpoints/face centers of the moving object/group stick to reference lines more reliably.

## Validation

- Python compileall passes.
- Existing test suite passes outside Blender.
