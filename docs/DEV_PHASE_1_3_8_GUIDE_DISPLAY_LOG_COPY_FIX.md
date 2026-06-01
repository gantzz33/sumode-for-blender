# DEV PHASE 1.3.8 - Guide Display + Log Copy Fix

## Fixes

- Fixed newly-created dashed guide lines becoming invisible in some Blender viewport configurations.
  - Dashed guides are still built from short curve splines.
  - Each dash now has a tiny viewport-only bevel and material color, while `hide_render=True` keeps guides out of final renders.
  - Guide objects are no longer forced to wire display, which could make zero-width curve splines disappear.
- Improved guide visibility consistency after refresh and when the guide collection had been hidden.
- Hardened the 操作记录 / 调试 “复制日志” button.
  - Clipboard write now uses Blender-version fallbacks.
  - If the log is missing or empty, the button copies a small diagnostic payload instead of failing.
  - If the OS clipboard is unavailable, the payload is written to a sidecar text file in the same temp folder.
- Replaced the potentially incompatible copy icon in the panel with a safer text icon.

## Validation

- `python -m compileall su_modeling_mode`
- `python su_modeling_mode/tests/run_tests.py`
