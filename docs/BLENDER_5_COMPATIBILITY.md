# Blender 5.x Compatibility Notes

This package keeps the stable SU Modeling Mode v1.2 modeling behavior and adds
Blender 5.x packaging/API compatibility.

## What changed

- Added `blender_manifest.toml` so Blender 5.x can install the package as an
  Extension via **Install from Disk**.
- Kept `bl_info` so Blender 4.x / legacy add-on installation still works.
- Added a GPU compatibility helper so overlay shader creation fails softly if a
  Blender 5.x graphics backend rejects a built-in shader name.
- Workspace creation now uses `context.temp_override(...)` when available,
  because Blender 5.x is stricter about operator context.

## Installation

For Blender 5.x, use **Edit > Preferences > Add-ons > Install from Disk** and
select the ZIP directly. Do not unzip the archive manually.

For Blender 4.5/4.x, the same ZIP can still be installed as a legacy add-on.
