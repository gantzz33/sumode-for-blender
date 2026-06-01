# DEV PHASE 1.3.4 - Move Target Snap Highlight

修复移动预览阶段目标对象特殊点颜色反馈不稳定的问题。

## Changes

- Move target snapping now filters out the currently moving selection while choosing target snap candidates.
- Destination object vertices / edge midpoints can win the snap search instead of being hidden by the preview-moving object.
- The actual snap candidate receives a larger colored 3D marker.
- A 2D mouse-near snap label is drawn using the same snap color.
- Interaction logs now include candidate filter counts and target snap object/type.

## Expected colors

- Vertex / curve point / guide point: green.
- Edge midpoint: red.
- Edge point / guide line: cyan.
- Face center / origin / bounds center: yellow.
