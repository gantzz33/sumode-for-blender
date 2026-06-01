# Dev Phase 1.5.13 - Push/Pull release route rollback, guarded snaps, and logging

## Reason

The v1.5.12 experimental split-face local stretch path produced poor geometry in the latest split-cube cases.  The user noted that the previous release branch handled this class better.  The uploaded Blender interaction log only contained the logger-enabled record, so this build also adds Push/Pull-specific logging for the next reproduction pass.

## Geometry changes

- Restored the release-style inward shell-face translation guard.
- Kept outward solid split/shell pushes on the restored CSG route selected by `pushpull_kernel.py`.
- Removed the special `_has_coplanar_neighbors -> _stretch_face_like_su` execution branch from the main Push/Pull entry point.
- Preserved Ctrl-copy topology extrusion, annular offset bands, through-hole topology, and double-click repeat.

## Inference changes

- Push/Pull still displays coloured inference points using the shared snap engine.
- Special point snaps are now distance-guarded and direction-guarded before they become the final Push/Pull distance.
- Parallel face reference alignment has priority over generic point snaps unless the point snap is very strong under the cursor.

## Logging changes

When the interaction logger is enabled, Push/Pull now records:

- tool invoke and cleanup;
- begin face/object/normal;
- snap change and snap rejection reason;
- periodic drag distance;
- execute result, topology kind, planned backend, used backend and plan reason;
- double-click repeat.
