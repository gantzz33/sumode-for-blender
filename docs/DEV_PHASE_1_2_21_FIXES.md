# Phase 1.2.21 Push/Pull split-face seam focus

This build returns to the v1.2.15 stable native-extrusion baseline and adds a very narrow seam cleanup for the first failing SketchUp case: pulling the lower half of a cube side split by a line.

Main idea:
- do not move partial vertices;
- do not guess/rebuild side faces manually;
- use Blender native region extrusion for solidity;
- then dissolve only original selected boundary edges that become coplanar side seams.

Safety gates:
- edge must come from the selected face original boundary;
- edge must be manifold after extrusion;
- adjacent faces must be coplanar;
- adjacent face normal must be perpendicular to the push direction;
- no global dissolve.
