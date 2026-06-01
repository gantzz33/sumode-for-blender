# v1.2.28 Push/Pull shell-face inward translation route

## Problem

After the restored v1.0 CSG backend fixed the lower split-face outward push, the
next shallow inward push on the upper shell face was still routed through CSG
Boolean difference.  It no longer misclassified as THROUGH_HOLE, but it still
produced a recessed/tunnel-style boolean cut with extra faces.

Debug logs showed the second operation was a clean shell face:

- `intent = CUT_INWARD`
- `topology_kind = SHELL_FACE`
- `used_backend = CSG_BOOLEAN`

## Fix

For `CUT_INWARD` on `SHELL_FACE`, route to the topology backend instead of CSG.
The topology backend now uses a conservative shell-face translation guard:

- no free single faces;
- no coplanar neighbours;
- every adjacent face must be a side face whose normal is approximately
  perpendicular to the push direction.

This is intended for the SketchUp default behaviour: move the selected shell
face inward and let adjacent planar side faces stretch, instead of subtracting a
boolean tunnel.

## Files

- `core/pushpull_kernel.py`
- `core/mesh_ops.py`
- `tests/test_pushpull_kernel.py`
