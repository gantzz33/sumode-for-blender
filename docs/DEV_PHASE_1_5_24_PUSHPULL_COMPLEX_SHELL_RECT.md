# v1.5.24 Push/Pull complex shell rectangular split fix

This version targets the split-cube sequence where model 1 is correct but model 2 still produced diagonal panels:

1. Create a cube.
2. Split one side face into upper/lower panels.
3. Push the upper panel inward.
4. Pull the lower panel outward.

The log showed the final lower-panel pull as `SHELL_FACE + EXTRUDE_OUTWARD`, with complex adjacent topology and the topology backend selected. The v1.5.23 mesh backend then used the complex-shell stretch path. That path still consumed repaired neighbour topology from the first inward recess, so it recreated diagonal panels.

The v1.5.24 fix treats this as the same semantic family as model 1: a rectangular split-region push. For positive outward pulls on exposed complex shell faces, the mesh backend now first invokes `_rectangular_region_pushpull_like_su()` and only falls back to `_stretch_face_like_su()` if rectangular normalization fails.

Expected console marker:

```text
[SU PushPull] V12.39 complex shell rectangular split push | distance=...
```
