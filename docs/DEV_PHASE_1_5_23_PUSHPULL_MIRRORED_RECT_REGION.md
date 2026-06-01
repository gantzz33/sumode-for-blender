# v1.5.23 Push/Pull Mirrored Rectangular Region Fix

Model 2 is the same split-side semantic case as model 1, but the previous inward recess can leave the selected lower shell face with a repaired BMesh footprint. Boolean and native face-region extrusion faithfully extruded that footprint, creating large diagonal panels.

This phase adds a narrow clean-rectangle builder for:

- split/coplanar inward recesses on solid sides;
- mirrored split shell outward pulls after a flipped-normal inward-first sequence.

The builder projects the clicked face to its push plane, reconstructs the rectangular region from its 2D envelope, removes only the selected start cap, then creates a moved cap plus four connector walls.
