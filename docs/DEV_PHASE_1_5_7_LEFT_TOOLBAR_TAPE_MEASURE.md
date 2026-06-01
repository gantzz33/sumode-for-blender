# DEV PHASE 1.5.7 - Left Toolbar Customization + Tape Measure Enhancements

## Summary

This phase adds a SketchUp-style primary toolbar on the left side of the 3D View and upgrades the Guide tool into a lightweight Tape Measure / Guide workflow.

## Left SU Toolbar

- Added `core/su_toolbar.py`.
- Draws a viewport-left primary toolbar while SU Mode is enabled.
- Toolbar can launch SU tools directly.
- Active tool is highlighted.
- Supports:
  - Show/hide toolbar.
  - Show labels / icon-only.
  - Small / large buttons.
  - Grouped / flat layout.
  - Per-tool visibility toggles.
  - Restore default toolbar.
- Toolbar click handling is integrated into:
  - `core/event_router.py` for idle SU Mode.
  - `tools/base_tool.py` so active modal tools can be interrupted by toolbar clicks.

## UI Panel

- Added right-sidebar customization section: “左侧主工具栏自定义”.
- This is a settings area only; the actual primary toolbar is the viewport-left toolbar.

## Guide / Tape Measure

- Guide tool is now presented as “参考线 / 测量”.
- Added `su_guide_create_on_confirm` WindowManager property.
- Supports creating guides or only measuring distance.
- Ctrl toggles create-guide vs measure-only mode while Guide tool is active.
- HUD shows distance / offset and current mode.
- Added `T` as SU shortcut for Guide / Tape Measure.

## Compatibility

- PushPull kernel untouched.
- Move, Rotate, Flip logic untouched except shared toolbar click interruption.
- Existing tests pass.
