# SU Modeling Mode v1.2.5 - Push/Pull Safe Geometry Rollback

This release responds to the severe v1.2.4 Push/Pull regression reports:

- Split cube face: local push/pull could create triangular side artifacts and open shells.
- Rectangle/circle free-face push/pull could lose side walls and fail to become a solid cube/cylinder.
- Offset-through-hole could report success while visually keeping caps or damaging the bottom/top ring.

## Root cause

The v1.2.4 cleanup pass dissolved coplanar manifold edges globally.  On a simple SU-style extrusion, many real structural edges are also adjacent to coplanar faces after face normal recalculation.  Dissolving those edges destroyed wall topology.

The through-hole cap cleanup was also too broad: it removed faces whose centers fell inside the projected loop.  For annular/ring topology this can match valid ring faces, not only caps.

## Fixes

1. Disabled global coplanar-edge dissolve for Push/Pull geometry.  Geometry safety is prioritized over hiding seams.
2. Replaced center-in-loop cap deletion with strict exact-loop cap deletion.
3. Reordered through-hole execution so the back ring must be successfully rebuilt before deleting the front face.
4. Disabled the shell-face vertex-translation path.  Shell faces now use the conservative topology extrusion path, which keeps meshes closed for whole faces and split subfaces.
5. Updated tests so they run both via the legacy local test runner and standard unittest discovery from the package root.

## Notes

This version intentionally accepts some visible internal seams while the real SU edge visibility/softening layer is still missing.  A visible seam is safer than deleting structural edges and producing broken solids.
