# Phase 1.2.22 Fixes

Goal: use the v1.0 push/pull behavior as a stable reference for the split cube side case.

Changes:

- Restored the v1.0 CSG Boolean backend implementation in `core/mesh_ops_pushpull_safe.py`.
- Routed ordinary outward pushes on coplanar subfaces and shell faces through the restored CSG backend.
- Routed ordinary inward cuts through CSG, while keeping explicit through-hole operations on the topology backend.
- Kept free single face prism push/pull on the topology path.

Reason:

The user confirmed that v1.0 can perform: cube side split into two faces -> push the lower face outward -> closed solid without the unwanted vertical seam.  v1.0 achieved this through the Boolean backend plus BMesh coplanar cleanup, not through the newer topology stretch experiments.
