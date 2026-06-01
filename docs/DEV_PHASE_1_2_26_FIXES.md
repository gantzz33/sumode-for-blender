# v1.2.26 Push/Pull CSG footprint stabilization

This build keeps the v1.2.25 intent fix: shallow inward pushes remain CUT_INWARD instead of being misclassified as THROUGH_HOLE.

Additional fixes:

- The restored CSG backend now projects the source face footprint onto a clean push/pull plane before building the temporary boolean prism.
- This reduces diagonal/dark artifacts caused by tiny epsilon skew after the first CSG union.
- Post-CSG cleanup runs a degenerate dissolve before remove-doubles and reports how many coplanar edges were dissolved.
- Debug diagnostics store topology kind, planned backend, used backend, and plan reason during development builds.

Target scenario:

1. Split a cube side face into two faces with the Line tool.
2. Push the lower face outward.
3. Push the upper face slightly inward.

The second action should record CUT_INWARD + CSG, not THROUGH_HOLE.
