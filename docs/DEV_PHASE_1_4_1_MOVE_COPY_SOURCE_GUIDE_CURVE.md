# DEV PHASE 1.4.1 - Move Copy Source Inference + Lightweight Curve Guides

## Goals

- Improve SU-style Move Copy so the source/copied geometry itself can be used as inference points.
- Revert guide display away from thick Mesh bars to lightweight grey Curve guide lines while preserving bidirectional snapping.

## Move Tool

- In normal Move target selection, moving objects are still filtered out to avoid self-snap noise.
- In Copy Move, the original selection remains in place, so selected source geometry is now allowed as snap/inference geometry.
- This supports the SU workflow: pick a cube left vertex as the base point, toggle Copy, snap to the cube right vertex, then type `*5`.
- Copy-source inference anchors now include mesh vertices, edge midpoints, face centers, object origins and bounds centers.

## Guide Tool

- New guides are Curve objects with a very small bevel and grey material, not Mesh bars.
- Guide objects keep logical start/end properties for stable snapping after moving the guide.
- Snap engine continues to skip guide display geometry and uses guide logical endpoints/line closest point instead.
- Existing Mesh-bar guides can be refreshed into Curve guide lines with the guide refresh operator.

## Validation

- Python compile checks pass.
- Existing unit test suite remains unchanged and should continue to pass.
