# v1.2.29 Stable Push/Pull Baseline

This release intentionally freezes the v1.2.28 Push/Pull fix as the current stable baseline.

## Protected regression

Scenario:

1. Start with Blender's default cube.
2. Use the Line tool to split one side face into an upper and lower rectangle.
3. Push/Pull the lower rectangle outward.
4. Push/Pull the remaining upper rectangle inward.

Expected behavior:

- Step 3 produces a closed solid.
- Step 3 does not leave the SketchUp `Ctrl`-style start seam/vertical line on the side.
- Step 4 is an ordinary shallow inward face movement, not a through-hole.
- Step 4 does not create a Boolean tunnel/recess structure.

## Stable routing contract

Do not change these routes without re-running the split-cube regression:

| Intent / topology | Backend | Reason |
|---|---|---|
| `EXTRUDE_OUTWARD` + `COPLANAR_SUBFACE` | `CSG_BOOLEAN` | Restored v1.0 behavior avoids default Push/Pull start seams. |
| `CUT_INWARD` + `SHELL_FACE` | `TOPOLOGY_KERNEL` | Uses shell-face translation, not Boolean subtraction. |
| `THROUGH_HOLE` | `TOPOLOGY_KERNEL` | Through-hole requires topology-aware opening and cap cleanup. |
| `FREE_SINGLE_FACE` outward | `TOPOLOGY_KERNEL` | Prism-style single-face creation remains topology-first. |

## Why this is the baseline

Earlier versions tried to remove the side seam by global dissolve, local dissolve, hidden edges, pairwise n-gon merging, group merging, and partial vertex movement.  Those approaches repeatedly caused broken side faces, triangles, tunnels, or open shells.

The current stable strategy is:

- Use the restored v1.0 CSG backend for split-face outward push operations.
- Use topology shell-face translation for the subsequent upper-face inward push.
- Keep through-hole logic separate from shallow inward push logic.

## Regression test names

The pure routing tests live in:

```text
su_modeling_mode/tests/test_pushpull_stable_routes.py
```

The GUI regression still needs manual Blender verification because the final geometry depends on Blender's Boolean and BMesh runtime.

Manual checklist:

```text
01 Cube side split -> lower outward push -> upper inward push
02 Rectangle face -> Push/Pull to box
03 Circle face -> Push/Pull to cylinder
04 Rectangle top offset -> through-hole
05 Triangle top offset -> through-hole
06 Circle/cylinder top offset -> through-hole
07 Sticky through shallow drag -> must not become through-hole
08 True through drag/reference snap -> must become through-hole
```

## Future work after this baseline

Recommended next features:

1. `Ctrl` Push/Pull mode: keep start face/start seam intentionally.
2. Double-click repeat Push/Pull validation against the new routing.
3. Offset tool robustness for rectangle, triangle, polygon, and circle loops.
