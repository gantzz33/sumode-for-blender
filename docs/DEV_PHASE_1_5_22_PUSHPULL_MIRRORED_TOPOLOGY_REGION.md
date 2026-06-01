# v1.5.22 Push/Pull mirrored split topology route

The model-2 sequence is the mirror/order variant of model 1: push upper split face inward, then pull lower split face outward. Logs showed the second step as a negative signed distance because the selected lower face normal was inward after the first recess. v1.5.21 normalized the vector but still sent the operation to CSG, and the repaired face footprint produced large diagonal panels.

This version keeps the normalized visual outward vector but executes the mirrored case with the topology region extrusion path and disables CSG fallback for that specific route. The mesh layer detects the inward-facing source face versus outward execution normal and uses a start-cap-removed SU-style region extrusion.
