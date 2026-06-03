# -*- coding: utf-8 -*-
"""
SU Modeling Mode - lightweight finite state machine.

Phase 1 purpose:
- provide a small, dependency-free FSM foundation for modal tools;
- keep tool code readable as interactions become multi-stage;
- make typing / snapping / dragging phases explicit.
"""

STATE_IDLE = "IDLE"
STATE_HOVER = "HOVER"
STATE_FIRST_CLICK = "FIRST_CLICK"
STATE_FIRST_POINT_SET = "FIRST_POINT_SET"
STATE_PREVIEW = "PREVIEW"
STATE_DRAGGING = "DRAGGING"
STATE_TYPING = "TYPING"
STATE_CONFIRMING = "CONFIRMING"
STATE_CANCELLED = "CANCELLED"
STATE_ERROR = "ERROR"

DEFAULT_STATES = {
    STATE_IDLE,
    STATE_HOVER,
    STATE_FIRST_CLICK,
    STATE_FIRST_POINT_SET,
    STATE_PREVIEW,
    STATE_DRAGGING,
    STATE_TYPING,
    STATE_CONFIRMING,
    STATE_CANCELLED,
    STATE_ERROR,
}


class SUStateMachine:
    """Small FSM intended for Blender modal operators.

    It deliberately avoids Blender API dependencies so it can be unit-tested in
    headless Python. Tools may subclass this or attach callbacks externally.
    """

    def __init__(self, initial_state=STATE_IDLE, allowed_states=None, transitions=None):
        self.allowed_states = set(allowed_states or DEFAULT_STATES)
        self.transitions = transitions or None
        self.state = initial_state if initial_state in self.allowed_states else STATE_IDLE
        self.previous_state = None
        self.history = []
        self.last_payload = None

    def can_transition(self, next_state):
        if next_state not in self.allowed_states:
            return False
        if self.transitions is None:
            return True
        allowed_next = self.transitions.get(self.state)
        if allowed_next is None:
            return True
        return next_state in allowed_next

    def transition_to(self, next_state, payload=None):
        if not self.can_transition(next_state):
            return False
        old_state = self.state
        self.on_exit(old_state, next_state, payload)
        self.previous_state = old_state
        self.state = next_state
        self.last_payload = payload
        self.history.append((old_state, next_state, payload))
        self.on_enter(next_state, old_state, payload)
        return True

    def on_enter(self, state, previous_state, payload=None):
        pass

    def on_exit(self, state, next_state, payload=None):
        pass

    def is_state(self, *states):
        return self.state in states

    def reset(self):
        return self.transition_to(STATE_IDLE)

    def cancel(self):
        return self.transition_to(STATE_CANCELLED)

    def error(self, payload=None):
        return self.transition_to(STATE_ERROR, payload)


__all__ = [
    "STATE_IDLE",
    "STATE_HOVER",
    "STATE_FIRST_CLICK",
    "STATE_FIRST_POINT_SET",
    "STATE_PREVIEW",
    "STATE_DRAGGING",
    "STATE_TYPING",
    "STATE_CONFIRMING",
    "STATE_CANCELLED",
    "STATE_ERROR",
    "SUStateMachine",
]
