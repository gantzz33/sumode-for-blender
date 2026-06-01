# Phase 1.5.14 - Push/Pull inward-first split-side recovery

This update targets the Blender regression where model 1 was already correct but model 2 remained broken:

1. Start with a cube side split into upper and lower faces.
2. Push the upper face inward.
3. Pull the lower face outward.

The operation log showed the second step as `topology_kind=SHELL_FACE` with `planned_backend=CSG_BOOLEAN`. Boolean union on this post-recess shell face produced ghost/twisted geometry in perspective view. The fix adds a shell-face translation capability flag and routes safe exposed shell outward pushes to the topology face-translation path, with Boolean fallback only when the side neighbours cannot remain planar.

The opposite order remains protected: coplanar split-face outward pulls still use the restored release CSG route.
