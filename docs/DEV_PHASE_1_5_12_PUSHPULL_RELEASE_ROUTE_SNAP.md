# Phase 1.5.12 - Push/Pull Release Route and Snap Inference

This phase addresses the Blender-side mismatch for split side Push/Pull examples where a cube side is divided by a line and the upper/lower regions are pushed in opposite directions.

## Geometry routing

The solid split/shell outward Push/Pull route now follows the earlier release behavior: use the CSG backend first for non-planar-sheet solid split faces. The topology backend remains active for free single faces, flat offset islands, inner-loop/ring regions, through holes and Ctrl copy mode.

This keeps the newer offset-ring and through-hole work while avoiding the topology-stretch artifacts observed in the latest split-side Blender screenshots.

## Inference feedback

Push/Pull now shares the same snap engine vocabulary as Move. During hover and drag it detects:

- world origin
- mesh vertices / endpoints
- edge midpoints
- edge points
- face centers
- object origins / bounds centers
- guide points and guide lines

During drag, a snapped point is projected onto the active Push/Pull normal and becomes the constrained push/pull distance. The overlay draws a colored 3D cross and a label beside the mouse.

## Notes

Blender does not expose a fully custom colored OS cursor for modal tools, so the implementation uses a near-cursor HUD label and colored 3D marker rather than replacing the system cursor bitmap.
