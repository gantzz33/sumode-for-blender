# DEV PHASE 1.5.9 - Push/Pull Stability + SU Session Shortcut

## Scope

This build continues from v1.5.8 and is not based on the v1.3 release-clean package.

## Push/Pull fixes

- Changed outward Push/Pull routing for shell faces, split faces and coplanar subfaces to prefer the topology stretch/extrude backend first.
- Kept the CSG Boolean backend as fallback instead of using it as the first path for common outward operations.
- Whole exposed shell faces now move/stretch in both directions, matching the SketchUp behavior where adjacent side faces extend instead of creating an extra Boolean volume.
- The mouse distance solver now uses the screen-projected push axis to stabilize the drag sign, preventing outward drags from becoming inward cuts under perspective ray geometry.
- Axis-aligned push normals are snapped when drift is only numerical noise.
- Local coplanar side-seam cleanup is now iterative so repeated Push/Pull operations can merge more than one side patch without stale BMesh references.

## One-key SU session shortcut

- Added an add-on preference and View3D panel setting for a configurable one-key SU session toggle.
- Default shortcut: `F8`.
- Pressing the shortcut while outside SU Mode creates/switches to the `SU Modeling` workspace and activates the SU event router.
- Pressing the same shortcut again exits SU Mode, clears the active tool, and optionally restores the previous workspace.
- The shortcut remains active even while the event router or a modal tool owns input.

## Verification

- `python3 -m compileall -q .`
- `python3 tests/run_tests.py`
- 42 tests passing.
