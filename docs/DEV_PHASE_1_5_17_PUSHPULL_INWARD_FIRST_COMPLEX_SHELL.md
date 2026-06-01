# DEV PHASE 1.5.17 - Push/Pull inward-first complex shell route

User regression: split a cube side, push the upper half inward first, then pull the lower half outward. Model 1, the outward-first order, was already correct; model 2 still left visible repair/start-cap artifacts.

Log observation: the second operation in model 2 was `SHELL_FACE + EXTRUDE_OUTWARD`, `has_complex_adjacent_topology=True`, `can_translate_shell_along_normal=False`, and the router chose `CSG_BOOLEAN`.

Fix: route complex shell outward pushes to the topology backend even when direct translation is unsafe. The topology backend falls through to local region extrusion, removes the start cap, and lets the existing recess walls survive. Simple non-translatable shell outward pushes still keep the restored CSG path.
