# DEV PHASE 1.4.5 - Guide Move Snap Fix

## Goal

Fix remaining bidirectional guide snapping issues after guide color was stabilized in v1.4.4.

## Changes

- Added Move-tool-specific wide guide acquisition so the cursor can reliably snap to completed SU guide lines.
- Added direct source-anchor to target-snap pairing.
  - Moving a guide now uses guide endpoints, guide midpoint, and the picked guide point as source anchors.
  - Moving geometry now allows object vertices, edge midpoints, face centers, origin, and bounds center to pair with guide line/endpoint snaps.
  - Copy Move still supports source-special-point alignment.
- Added logging for guide mouse snap selection and source-anchor target pairing.

## Expected behavior

- Move tool can pick base points on reference lines.
- Selected guide lines can move and snap accurately to model vertices/midpoints/face centers.
- Selected geometry/groups can move so their special points snap accurately onto guide lines.
