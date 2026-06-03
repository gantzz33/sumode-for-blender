# -*- coding: utf-8 -*-
"""
SU Modeling Mode - Push/Pull intent classifier.

Phase 1.2 purpose:
- make Push/Pull behavior explicit instead of hiding mode decisions in if/else;
- separate user intent classification from mesh execution;
- keep this module Blender-light so it can be unit-tested in headless mode.

This is not the final geometry kernel. It is the routing layer that lets the
next iterations replace each semantic path independently:
- EXTRUDE_OUTWARD
- CUT_INWARD
- THROUGH_HOLE
- FACE_MOVE / FACE_OFFSET later
"""

from dataclasses import dataclass

PUSH_PULL_EXTRUDE_OUTWARD = "EXTRUDE_OUTWARD"
PUSH_PULL_CUT_INWARD = "CUT_INWARD"
PUSH_PULL_THROUGH_HOLE = "THROUGH_HOLE"
PUSH_PULL_REFERENCE_ALIGN = "REFERENCE_ALIGN"
PUSH_PULL_NOOP = "NOOP"

MIN_DISTANCE = 0.0005


@dataclass
class PushPullIntent:
    mode: str = PUSH_PULL_NOOP
    distance: float = 0.0
    use_legacy_topology: bool = False
    use_csg: bool = False
    reason: str = ""

    @property
    def is_valid(self):
        return self.mode != PUSH_PULL_NOOP and abs(self.distance) >= MIN_DISTANCE


def is_through_distance(distance, through_distance=None, sticky=False, tolerance_ratio=0.035):
    """Return True only for an intentional through-hole push.

    Earlier builds treated ``sticky=True`` as an unconditional through-hole.  In
    the split-cube test this misclassified a shallow upper-face inward push
    (for example distance=-0.2, through_distance≈-2.0) as THROUGH_HOLE, which
    sent the operation to the topology hole-punch path and produced the large
    diagonal/black artifacts shown in the debug screenshots.

    Sticky through-snap is now only a *snap confidence* signal.  The resolved
    distance still has to be close to the back-face distance, or at least most
    of the way through the solid.  Ordinary shallow inward pushes therefore stay
    CUT_INWARD and use the restored CSG backend.
    """
    if distance is None or through_distance is None:
        return False
    if distance >= -MIN_DISTANCE or through_distance >= -MIN_DISTANCE:
        return False

    tolerance = max(0.002, abs(through_distance) * tolerance_ratio)
    if abs(distance - through_distance) <= tolerance:
        return True

    # SketchUp reports the offset as limited when the push passes the opposite
    # parallel face.  Treat an overshoot as a through-hole intent instead of a
    # deeper blind cut.
    if distance <= through_distance:
        return True

    if sticky:
        # Sticky hover/capture can remain active while the user drags only a
        # small distance.  Require a substantial depth before treating it as a
        # hole punch.  85% keeps true through snaps while avoiding shallow cuts.
        return abs(distance) >= abs(through_distance) * 0.85

    return False


def classify_pushpull_intent(
    distance,
    through_distance=None,
    sticky_through=False,
    has_reference_snap=False,
    reference_distance=None,
):
    """Classify Push/Pull operation into an explicit semantic mode.

    The classifier intentionally favors correctness and debuggability over being
    clever. Mesh execution is delegated to pushpull_ops.py.
    """
    if distance is None or abs(distance) < MIN_DISTANCE:
        return PushPullIntent(mode=PUSH_PULL_NOOP, distance=0.0, reason="distance too small")

    if has_reference_snap and reference_distance is not None:
        # Reference snap only changes the resolved distance. The semantic mode is
        # still decided by sign / through-hole relation below.
        distance = reference_distance

    if is_through_distance(distance, through_distance, sticky_through):
        return PushPullIntent(
            mode=PUSH_PULL_THROUGH_HOLE,
            distance=distance,
            use_legacy_topology=True,
            use_csg=False,
            reason="negative distance close to back face / through snap",
        )

    if distance < -MIN_DISTANCE:
        return PushPullIntent(
            mode=PUSH_PULL_CUT_INWARD,
            distance=distance,
            use_legacy_topology=False,
            use_csg=True,
            reason="negative distance, non-through cut/inward push",
        )

    return PushPullIntent(
        mode=PUSH_PULL_EXTRUDE_OUTWARD,
        distance=distance,
        use_legacy_topology=False,
        use_csg=True,
        reason="positive distance, outward extrusion",
    )


__all__ = [
    "PUSH_PULL_EXTRUDE_OUTWARD",
    "PUSH_PULL_CUT_INWARD",
    "PUSH_PULL_THROUGH_HOLE",
    "PUSH_PULL_REFERENCE_ALIGN",
    "PUSH_PULL_NOOP",
    "PushPullIntent",
    "is_through_distance",
    "classify_pushpull_intent",
]
