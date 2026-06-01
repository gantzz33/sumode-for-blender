# DEV PHASE 1.4.8 - Guide Snap Harden, World Origin Snap, Viewport Defaults

## Goals

- Stabilize Move snapping between geometry and SU reference lines.
- Avoid large jumps on long guides by not using arbitrary guide-under-mouse points as the raw movement delta for geometry-to-guide snapping.
- Add world origin snapping so Move can acquire the XYZ intersection point.
- Add SU workspace viewport options for hiding the floor/grid by default and showing XYZ axes by default.

## Move Tool Changes

- Added a world-origin snap candidate at `(0, 0, 0)` with the label `世界原点`.
- Added special snap merge logic so world origin and guide snaps can compete with normal mesh snaps.
- Changed geometry-to-guide movement so a guide line under the cursor no longer becomes the raw movement point. The tool now uses the construction-plane mouse delta, then projects moving source anchors onto the guide.
- Changed guide mouse acquisition to first intersect the mouse ray with the guide working Z plane, then project that point onto the guide line. This is more stable than ray/line closest approach in far perspective views.

## Workspace / Unit UI Changes

- Added preference: `hide_su_floor_grid_by_default`.
- Added preference: `show_su_xyz_axes`.
- Exposed both in the SU panel under `工作区 / 单位设置`.
- SU viewport style now applies these defaults when entering/creating the SU workspace.

## Validation

- `python -m compileall` passes.
- Existing unit tests pass.
