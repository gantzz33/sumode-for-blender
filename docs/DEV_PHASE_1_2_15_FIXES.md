# SU Modeling Mode v1.2.15 Fixes

## Focus

The v1.2.14 native BMesh extrusion path restored solid output for the split-cube Push/Pull case, but the second inward push on the upper half could still be routed as a whole shell-face translation. After the lower half has been pulled, the neighbouring side faces are no longer simple cube-side quads; translating only the upper face vertices makes those neighbours non-planar, which Blender displays as diagonal/triangular side panels.

## Change

Added `_has_complex_adjacent_topology()` in `core/mesh_ops.py`. The inward shell-move route is now allowed only for clean manifold shell panels whose neighbouring faces are simple quads. If adjacent topology has become compound/ngon/triangular because of a previous local Push/Pull, the operation falls back to the local SU-style extrude/cut path instead of moving shared vertices.

## Intent

- Keep v1.2.14 native `bmesh.ops.extrude_face_region` path.
- Preserve already-successful through-hole cases.
- Avoid the side-triangle artifacts in the split cube scenario.
- Avoid global dissolve or hidden-edge-only fixes.
