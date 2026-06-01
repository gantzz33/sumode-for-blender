# DEV Phase 1.4.6 - Guide Move Snap Harden

## Goals

Fix guide/reference-line snapping in SU Move Tool based on field logs.

## Changes

- Fixed `_guide_snap_for_preview_point()` so guide inference no longer silently fails when moving geometry toward a guide line.
- Added selected-guide base snapping: when moving a guide, the first Move click can snap to the selected guide endpoint or line point itself.
- Kept stage-1 behavior that excludes the moving guide as a destination target, so a guide does not snap to itself while being moved.
- Improved logging for selected guide base snap acquisition.

## Expected Behavior

- Select a guide, activate Move, click on the guide: the base point is acquired from the guide instead of the construction plane.
- Drag the guide to model vertices/midpoints/face centers: the guide anchor should align to the target snap.
- Select geometry, activate Move, drag its vertices/midpoints/face centers close to a guide: source anchors should snap to the guide line/endpoint.
