# v1.5.11 Push/Pull split-face and repeat refinement

This build continues from v1.5.10 and targets the latest SketchUp probe data:

- split cube side, lower half pushed outward first, then upper half pushed inward;
- split cube side, upper half pushed inward first, then lower half pushed outward;
- typed top-face Push/Pull distance followed by repeated double-clicks.

## Geometry changes

- Added a SketchUp-style split-subface stretch path for non-Ctrl Push/Pull.
- Coplanar split edges now create the step/recess connector wall, while adjacent non-coplanar shell panels are stretched instead of duplicated by a naive region extrusion.
- Whole shell-face translation is guarded by a dry-run planarity check. If a neighbouring face would twist, the operation falls back to the safer topology path.
- This directly reduces duplicate side panels, diagonal artifacts, and Ctrl-style start seams on the two split-side ordering cases.

## Double-click repeat changes

- The last Push/Pull is now stored as both a signed distance and a world-space delta vector.
- Double-click repeat projects that vector onto the newly clicked face normal, so repeated upward pushes continue upward even if a mesh rebuild changes the cap face normal orientation.
- Double-click dispatch is more robust when Blender emits an initial `PRESS` event before the `DOUBLE_CLICK` event.

## Validation

- `python3 -m compileall -q .`
- `python3 tests/run_tests.py`
