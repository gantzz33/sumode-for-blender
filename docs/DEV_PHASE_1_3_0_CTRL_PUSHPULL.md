# SU Modeling Mode v1.2 release - Ctrl Push/Pull Semantics

## Goal

v1.2.28-v1.2.30 stabilized the default Push/Pull routes:

- solid split subface outward push -> restored v1.0 CSG Boolean route;
- shell-face shallow inward push -> topology face translation;
- free single face / flat offset island -> topology prism route;
- through-hole -> topology through-hole route.

v1.2 release adds the first explicit SketchUp-style Ctrl Push/Pull semantic layer.

## Behavior

Default Push/Pull remains unchanged.  Holding **Ctrl** while confirming Push/Pull enables copy mode:

- default mode tries to remove/avoid the start seam;
- Ctrl copy mode preserves the start face / start seam by forcing the topology prism route for non-through Push/Pull operations;
- true through-hole operations remain topology through-hole operations and are not changed by Ctrl.

## Changed Files

- `tools/pushpull_tool.py`
- `core/pushpull_ops.py`
- `tests/test_pushpull_ctrl_copy_routes.py`

## Regression Rule

Do not change the v1.2.30 default routes while adding Ctrl behavior.  Ctrl is an override layer, not a replacement for the stable default Push/Pull route table.
