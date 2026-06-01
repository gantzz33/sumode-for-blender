# DEV Phase 1.4.10 - Flip Hover Stability Fix

## Fixes

- Fixed SU Flip translucent planes disappearing when the mouse entered a plane.
- Root cause: projected 2D polygon center calculation used `Vector()` as a zero-dimensional seed; when a mouse hit occurred, adding 2D screen vectors could raise a dimension mismatch and collapse the modal tool.
- Hover axis update is now exception-safe; errors are logged but no longer remove draw handlers.
- Added `log_event()` convenience wrapper to the interaction logger so Flip tool debug records are written when operation logging is enabled.

## Validation

- Static compile check.
- Existing unit tests.
