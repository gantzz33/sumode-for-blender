# v1.2.27 Push/Pull CSG axis-normal stabilization

## Problem
After the successful lower split-face outward push, the upper face can report a
slightly skewed normal such as `(1.0, 0.0, -0.0001)`.  If that tiny numerical
residue is used to build the next CSG cutter, the cutter becomes a very thin
wedge rather than a clean rectangular prism.  The boolean operation then creates
extra sliver faces and diagonal artifacts during a shallow inward push.

## Fix
- Snap almost-axis-aligned push/pull normals to the dominant world axis before
  building the CSG prism.
- Keep non-axis and genuinely sloped faces unchanged.
- Project prism footprint points onto the snapped plane as in v1.2.26.
- After applying the boolean, snap vertices very close to CSG bounding planes
  back onto those planes to remove epsilon offsets like `x=0.9999`.

## Files changed
- `core/mesh_ops_pushpull_safe.py`
- `__init__.py`
