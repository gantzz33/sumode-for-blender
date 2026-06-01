# Phase 1.2.23 Push/Pull CSG Inward Cleanup

This build keeps the v1.2.22 routing change that restored the v1.0 CSG backend for ordinary split-face push/pull operations.

## Focus

The lower split face can now be pushed outward cleanly using the restored CSG path.  The remaining issue is the next inward push on the upper face, where the boolean cutter can inherit redundant/collinear vertices from the previous CSG result and generate triangular dark artifacts.

## Change

`core/mesh_ops_pushpull_safe.py` now normalizes the temporary boolean prism footprint before building the prism:

- remove duplicate world-space points;
- remove collinear redundant loop vertices;
- for over-detailed convex footprints, use the equivalent convex hull only when the area is effectively unchanged;
- keep genuine concave faces unchanged.

This is intended to make the second CSG cut use a clean rectangle-like cutter instead of a degenerate n-gon cutter.

## Files touched

- `core/mesh_ops_pushpull_safe.py`
- `__init__.py`

## Test

Headless unit tests: 32 passed.
