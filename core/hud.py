# su_modeling_mode/core/hud.py
# -*- coding: utf-8 -*-
"""Shared SU-style HUD helpers.

The visual style intentionally follows the current Move tool HUD because that
has become the most readable/stable interaction feedback in this add-on.
"""

HUD_X = 40
HUD_Y = 40
HUD_FONT_SIZE = 22
HUD_MAIN_COLOR = (1.0, 1.0, 0.0, 1.0)
HUD_HINT_COLOR = (0.9, 0.95, 1.0, 0.92)
HUD_INFO_COLOR = (1.0, 1.0, 1.0, 1.0)
HUD_COPY_COLOR = (0.0, 1.0, 1.0, 1.0)


def _clean(parts):
    return [str(p) for p in parts if p is not None and str(p).strip()]


def make_hud_text(*parts):
    return " | ".join(_clean(parts))


def draw_hud(renderer, *parts, x=HUD_X, y=HUD_Y, font_size=HUD_FONT_SIZE, color=HUD_MAIN_COLOR):
    if renderer is None:
        return ""
    text = make_hud_text(*parts)
    if text:
        renderer.draw_text(text, x=x, y=y, font_size=font_size, color=color)
    return text


def draw_hint(renderer, text, x=HUD_X, y=67, font_size=15, color=HUD_HINT_COLOR):
    if renderer is not None and text:
        renderer.draw_text(str(text), x=x, y=y, font_size=font_size, color=color)


def draw_mouse_hint(renderer, text, mouse_x=40, mouse_y=80, y_offset=18, font_size=18, color=HUD_INFO_COLOR):
    if renderer is not None and text:
        renderer.draw_text(
            str(text),
            x=max(8, int(mouse_x) + 18),
            y=max(8, int(mouse_y) + int(y_offset)),
            font_size=font_size,
            color=color,
        )


def draw_copy_plus(renderer, mouse_x=40, mouse_y=80):
    if renderer is None:
        return
    renderer.draw_text("+ 复制模式", x=HUD_X, y=78, font_size=28, color=HUD_COPY_COLOR)
    renderer.draw_text("+", x=max(8, int(mouse_x) + 18), y=max(8, int(mouse_y) - 16), font_size=34, color=HUD_COPY_COLOR)



def _snap_label_and_color(snap_or_label, fallback_color=HUD_INFO_COLOR):
    """Return (label, color) for any snap-like object.

    Drawing tools use two snap systems: the shared SUSnapCandidate and the older
    inference SnapResult.  This helper keeps the mouse-side text color aligned
    with the marker color used by Move: endpoints/vertices green, midpoints red,
    edge/guide cyan, face/center/origin yellow.
    """
    if snap_or_label is None:
        return "", fallback_color

    # Plain strings are kept for non-snap labels such as axis-lock or close-loop.
    if isinstance(snap_or_label, str):
        return snap_or_label, fallback_color

    # Shared snap engine candidate.
    try:
        label = snap_or_label.display_label()
    except Exception:
        label = getattr(snap_or_label, 'label', None) or str(snap_or_label)

    color = getattr(snap_or_label, 'color', None)

    # InferenceSnapper uses kind; shared snap engine uses type.
    if color is None:
        kind = getattr(snap_or_label, 'kind', None)
        if kind:
            inference_colors = {
                "ENDPOINT": (0.15, 1.0, 0.15, 1.0),
                "MIDPOINT": (1.0, 0.1, 0.1, 1.0),
                "PERPENDICULAR": (1.0, 0.2, 1.0, 1.0),
                "CENTER": (1.0, 0.85, 0.1, 1.0),
                "ON_EDGE": (0.0, 0.8, 1.0, 1.0),
                "ON_FACE": (1.0, 0.85, 0.1, 1.0),
            }
            color = inference_colors.get(str(kind), None)

    if color is None:
        try:
            from .snap_engine import snap_color_for_candidate
            color = snap_color_for_candidate(snap_or_label, default=fallback_color)
        except Exception:
            color = fallback_color

    return label, color or fallback_color


def draw_snap_mouse_label(renderer, snap_or_label, mouse_x=40, mouse_y=80, y_offset=18, font_size=18, color=None):
    """Draw a Move-tool-style snap label next to the mouse.

    When color is omitted the text color follows the snap marker color.  This is
    important for SU-style inference feedback: vertex/endpoints are green, edge
    midpoints are red, edge/guide points are cyan, face/center/origin points are
    yellow.
    """
    if renderer is None or snap_or_label is None:
        return ""
    fallback = HUD_INFO_COLOR if color is None else color
    label, auto_color = _snap_label_and_color(snap_or_label, fallback_color=fallback)
    if not label:
        return ""
    draw_mouse_hint(renderer, label, mouse_x=mouse_x, mouse_y=mouse_y, y_offset=y_offset, font_size=font_size, color=(auto_color if color is None else color))
    return label
