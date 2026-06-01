# DEV Phase 1.2.14 - Push/Pull Native Region Extrusion

## Goal

Fix the remaining split-cube side Push/Pull regression without breaking the already-working through-hole paths.

## Changes

- Replaced the default non-through Push/Pull geometry path with `bmesh.ops.extrude_face_region`.
- For faces on an existing solid, removes the start cap after extrusion so default Push/Pull does not behave like Ctrl/copy Push/Pull.
- Keeps the original cap only for free single faces so rectangle/circle faces still become closed solids.
- Runs only a local coplanar side n-gon merge around touched vertices to remove SU-default side seams.
- Leaves through-hole, rectangular/triangular/circular offset-hole paths unchanged.

## Test focus

1. Cube side split in two, pull lower face outward, then push upper face inward.
2. Rectangle/circle free face direct Push/Pull into a solid.
3. Rectangle/triangle/circle offset through-hole cases.
