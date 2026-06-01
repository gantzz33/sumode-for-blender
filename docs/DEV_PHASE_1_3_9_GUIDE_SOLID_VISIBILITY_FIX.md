# DEV PHASE 1.3.9 - Guide Solid Visibility Fix

## Goal

Field logs showed `guide_committed` succeeded, but newly created reference lines were not visible in the viewport. This indicated the Guide Tool commit path worked and the issue was in guide object visibility / viewport representation.

## Changes

- Switched guide display from dashed curves to a stable solid grey helper line.
- Rebuild existing guide visuals as a single bevelled curve segment instead of many dashed splines.
- Use opaque grey material and solid viewport display for reliability.
- Ensure the `_SU_Guides` collection is linked to the active scene even if it already existed from a prior addon reload or saved file.
- Creating a guide now forces guide visibility on, so a committed guide appears immediately.
- Added richer `guide_committed` log data: object name, object type, endpoints, collection names, hide flags, and `visible_get()`.
- Updated panel text from “刷新虚线” to “刷新实线”.

## Notes

The dashed-guide visual style is deferred until a viewport-drawing implementation can be made reliable across Blender versions. SU-style usability requires reference lines to be visible above all else.
