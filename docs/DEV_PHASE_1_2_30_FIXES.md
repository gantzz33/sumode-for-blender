# v1.2.30 Push/Pull routing fixes

This version preserves the v1.2.29 stable split-cube baseline and fixes two new regressions found during manual testing.

## Fixed cases

1. Free single triangular face pushed upward along Z.
   - Before: negative-distance free single faces were routed to the CSG Boolean backend, which has no existing solid to cut and could become a no-op.
   - Now: FREE_SINGLE_FACE + CUT_INWARD routes to the topology prism backend.

2. Flat circular/offset face pushed upward.
   - Before: flat coplanar offset subfaces were routed to CSG because they share coplanar neighbors, which produced a malformed structure.
   - Now: COPLANAR_SUBFACE + EXTRUDE_OUTWARD routes to topology when the whole mesh is a planar sheet along the selected face normal.

## Preserved stable behavior

- Solid split lower face outward push remains CSG_BOOLEAN to avoid Ctrl-style start seams.
- Solid shell-face inward push remains TOPOLOGY_KERNEL shell translation.
- Through-hole remains TOPOLOGY_KERNEL.

## Added tests

- FREE_SINGLE_FACE + CUT_INWARD -> TOPOLOGY_KERNEL.
- Flat COPLANAR_SUBFACE + EXTRUDE_OUTWARD -> TOPOLOGY_KERNEL.
