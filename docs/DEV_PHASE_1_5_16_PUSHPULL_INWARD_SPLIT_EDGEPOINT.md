# v1.5.16 Push/Pull inward-first split cleanup

This version targets the remaining split-cube model 2 regression:

1. split a cube side with a line;
2. push the upper half inward;
3. pull the lower half outward.

The log showed the first inward operation being routed as `COPLANAR_SUBFACE + CUT_INWARD` through CSG, with a continuous `EDGE_POINT` snap supplying a non-clean distance. The next outward push then inherited the skewed repair topology.

Changes:

- `COPLANAR_SUBFACE + CUT_INWARD` now routes to the topology backend as a local SU-style recess.
- `EDGE_POINT` remains visible as an inference cue but no longer drives Push/Pull distance.
- Discrete anchors (`VERTEX`, `EDGE_MID`, `FACE_CENTER`, `OBJECT_ORIGIN`) still drive distance when accepted by the existing guards.

