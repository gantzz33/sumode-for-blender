# DEV PHASE 1.5.8 - Continuous Line Tool + Floating Toolbar

## Summary

This phase fixes two usability issues reported in v1.5.7:

1. Line Tool could not continue drawing a polyline after the first free-space segment.
2. The viewport-left SU toolbar overlapped Blender's native toolbar and lacked position/order/text/icon customization.

## Line Tool

- Removed the free-space segment reset behavior that broke continuous drawing.
- Added a live `SU_Edges` chain object so each clicked free-space segment becomes visible while the in-memory point chain stays alive.
- Closing a free-space loop now creates a standalone `SU_Face` and removes the temporary live edge-chain object to avoid duplicate loose edges.
- Enter is now handled directly in `SULineTool.on_confirm()` because `SUBaseTool` routes Enter there before `on_modal()` can process it.
- Enter behavior:
  - with an active preview segment: commits the preview segment;
  - with no pending preview: finishes the open chain and resets the tool.

## Floating Toolbar

- Converted the fixed left toolbar into a floating overlay palette.
- Default X position changed to avoid Blender's native left toolbar.
- Added title-bar dragging.
- Added toolbar lock and collapse state.
- Added X/Y position and column count settings.
- Added per-tool visibility, order, custom display label and custom text icon.
- Added up/down ordering operators in the SU Mode sidebar.
- Updated `event_router.py` and `base_tool.py` so toolbar drag/collapse events work both while idle and while a modal SU tool is active.

## Compatibility

- Existing unit tests pass.
- Push/Pull, Move, Rotate and Guide geometry logic is untouched.
