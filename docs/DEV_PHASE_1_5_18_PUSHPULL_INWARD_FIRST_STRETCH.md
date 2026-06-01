# v1.5.18 Push/Pull inward-first split stretch route

This pass targets the remaining mismatch in the split cube side regression:

1. Split a cube side into upper/lower faces.
2. Push the upper face inward.
3. Pull the lower face outward.

The log showed the second model using `COPLANAR_SUBFACE + CUT_INWARD -> TOPOLOGY_KERNEL` for the first step and `SHELL_FACE + EXTRUDE_OUTWARD -> TOPOLOGY_KERNEL` for the second step. The backend was correct at the planning layer, but mesh execution still fell through to native region extrusion, which can leave a small start-cap/repair panel in Blender.

Changes:

- Shallow inward coplanar split faces now execute with `_stretch_face_like_su()` after through-hole detection fails.
- Complex outward shell faces now execute with `_stretch_face_like_su()` before native region extrusion fallback.
- The already-correct outward-first model is preserved: coplanar outward remains on the restored release CSG route and the subsequent shell inward move remains face translation.
