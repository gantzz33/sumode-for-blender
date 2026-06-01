# DEV PHASE 1.4.2 - Guide Color Customization + Move-to-Guide Inference

## Goals

- Add user-facing guide color customization in the SU sidebar.
- Keep guide display lightweight and SU-like: colored Curve guide lines, not thick Mesh bars.
- Improve Move Tool guide snapping so a whole selected object/group/collection can snap its own special points to guide lines.

## Changes

### Guide color

- Added `WindowManager.su_guide_color` as a color picker property.
- Added `su_mode.apply_guide_color` to refresh existing guide object/material colors.
- New guides use the configured color immediately.
- Existing guides can be recolored from the `参考线管理` panel.

### Move Tool guide snapping

- Added source-anchor-to-guide inference for normal Move and Copy Move.
- Moving selection special points now include vertices, edge midpoints, face centers, object origin, and bounds center.
- If a previewed source special point gets close to a guide line, Move Tool adjusts delta so that special point lands on the guide.
- This improves the workflow where a selected group/collection is moved until one of its vertices/midpoints/face centers snaps to a reference line.

### Notes

- Copy Move source-geometry snapping remains available.
- Guide snapping remains bidirectional: objects can snap to guides, and guide objects can move/snap to geometry.
