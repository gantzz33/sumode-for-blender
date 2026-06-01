# DEV PHASE 1.5.2 - Snap Labels and Guide Sensitivity

## Scope

Focused UX cleanup after v1.5.1 field testing.

## Changes

- Rectangle tool snap marker now uses the same snap-type color mapping as Move.
- Rectangle, Line, Circle/Polygon and Arc tools now draw a Move-style snap label near the mouse.
- Shared HUD helper added for snap labels so drawing tools do not duplicate label rendering logic.
- Guide-line snapping now uses a more robust multi-strategy acquisition path in the shared snap engine.
- Move tool guide snapping now chooses the visually closest guide point from multiple methods and uses a larger guide acquisition radius for close-up views.

## Notes

- Push/Pull core/kernel was not modified.
- Changes are limited to HUD/snap feedback and guide acquisition behavior.
