# v1.5.20 Push/Pull mirrored split normal fix

This phase targets the user's model 2 regression:

1. create a cube;
2. split a side face with a line;
3. push the upper half inward;
4. pull the lower half outward.

After step 3 Blender can expose the lower panel with an inward-facing normal.
The modal distance is then negative even though the geometric operation is an
outward pull. Earlier versions routed this as a shell inward topology operation,
which produced the visible ghost/diagonal panels.

The fix adds `face_normal_points_inward` to topology diagnostics. When a shell
face is complex-adjacent and its normal points back toward the object bounds
center, a negative signed distance is treated as the mirrored form of the stable
model 1 outward split operation and routed through the restored release CSG
backend.
