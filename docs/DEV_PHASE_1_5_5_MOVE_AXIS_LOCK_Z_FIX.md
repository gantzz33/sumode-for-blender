# DEV Phase 1.5.5 - Move Axis Lock and Z Drag Fix

- Move tool axis lock now supports the same arrow keys as Rotate:
  - Right Arrow: red / X
  - Left Arrow: green / Y
  - Up Arrow: blue / Z
- Existing X/Y/Z lock keys remain available for compatibility.
- Fixed Z-axis locked movement: the tool now uses screen-space axis projection instead of intersecting the mouse ray with the base Z plane, avoiding zero movement or huge jumps.
- Updated Move HUD/status text to emphasize arrow-key axis locking.
