# DEV PHASE 1.5.21 - Push/Pull Mirrored Execution Vector Fix

## Problem

The split-cube regression has two mirrored user workflows:

1. Lower split side face outward, then upper side face inward.
2. Upper split side face inward, then lower side face outward.

The first workflow is stable because the initial outward lower-face operation is executed as a restored-release CSG UNION with a positive distance and an outward normal.

In the second workflow, after the upper recess is built, Blender can expose the lower face with its normal flipped inward. The user action is still geometrically an outward pull, but the tool receives it as a negative `CUT_INWARD` distance along the flipped normal. v1.5.20 routed this to the same CSG backend, but passed the negative distance through. The safe CSG backend uses distance sign to choose UNION versus DIFFERENCE, so the mirrored outward pull became a DIFFERENCE prism and produced diagonal/ghost panels.

## Fix

Normalize the mirrored split-side execution vector before invoking the backend:

- Detect `face_normal_points_inward == True`.
- Require complex shell adjacency and CSG routing.
- Convert `distance = -d` to `distance = +d`.
- Flip `normal_world` to the true outward direction.
- Preserve the user-facing/logged intent as `CUT_INWARD`, but add execution diagnostics.

This makes model 2 actually reuse model 1's stable CSG UNION geometry path instead of only sharing the backend name.

## Diagnostics

Push/Pull logs now include:

- `mirrored_split_outward`
- `execution_distance`
- `execution_normal_world`

These fields confirm whether the mirrored route was normalized before execution.
