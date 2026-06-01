# v1.2.25 Push/Pull Through-Snap Intent Guard

## Problem

Debug logs showed the second step in the split-cube test was routed as
`THROUGH_HOLE` even though the user only dragged the upper face inward by
`-0.2` while the back-face distance was about `-2.0`.

That happened because `sticky_through=True` was treated as an unconditional
through-hole request. The topology hole-punch backend then operated on a shallow
cut and created diagonal/black artifacts.

## Fix

`is_through_distance()` now requires the resolved distance to be close to the
back-face distance, even when sticky through snap is active. Sticky snap can only
promote the action to through-hole when the drag/input is at least 85% of the
actual through distance.

## Expected behavior

- Shallow inward push on the upper split face: `CUT_INWARD` -> CSG backend.
- True push-to-back / numeric through depth: `THROUGH_HOLE` -> topology backend.
- The successful lower-face outward CSG path from v1.2.22 is unchanged.
