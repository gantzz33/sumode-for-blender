# -*- coding: utf-8 -*-
"""Small GPU compatibility helpers for Blender 3.6 - 5.x.

Blender 5.x keeps the high level ``gpu`` module, but users may run with newer
backends/drivers where shader creation can fail earlier than drawing.  These
helpers centralize fallback behavior so overlay/HUD failures do not prevent the
add-on from loading or the tools from running.
"""

try:
    import gpu  # type: ignore
except Exception:  # pragma: no cover - only outside Blender
    gpu = None

try:
    from gpu_extras.batch import batch_for_shader  # type: ignore
except Exception:  # pragma: no cover - only outside Blender
    batch_for_shader = None


def shader_from_builtin(name="UNIFORM_COLOR"):
    """Return a built-in shader or ``None`` if unavailable.

    The add-on only needs simple overlay lines.  If Blender 5.x or a graphics
    backend rejects a built-in shader name, failing softly is better than
    blocking registration or the active modeling operation.
    """
    if gpu is None:
        return None
    candidates = [name]
    # Keep aliases centralized for future Blender API changes.
    if name == "UNIFORM_COLOR":
        candidates += ["POLYLINE_UNIFORM_COLOR", "SMOOTH_COLOR"]
    for candidate in candidates:
        try:
            return gpu.shader.from_builtin(candidate)
        except Exception:
            continue
    return None


def draw_polyline_2d(vertices, indices=None, color=(1.0, 0.7, 0.0, 1.0), line_width=2.0):
    """Draw 2D line segments if GPU drawing is available."""
    if gpu is None or batch_for_shader is None or not vertices:
        return False
    shader = shader_from_builtin("UNIFORM_COLOR")
    if shader is None:
        return False
    if indices is None:
        indices = [(i, i + 1) for i in range(len(vertices) - 1)]
    try:
        batch = batch_for_shader(shader, "LINES", {"pos": vertices}, indices=indices)
        try:
            gpu.state.line_width_set(line_width)
        except Exception:
            pass
        try:
            gpu.state.blend_set("ALPHA")
        except Exception:
            pass
        shader.bind()
        try:
            shader.uniform_float("color", color)
        except Exception:
            pass
        batch.draw(shader)
        try:
            gpu.state.blend_set("NONE")
        except Exception:
            pass
        return True
    except Exception:
        return False



def draw_filled_triangles(vertices, indices=None, color=(1.0, 1.0, 1.0, 0.18)):
    """Draw filled 3D triangles/quads with alpha blending if GPU drawing is available."""
    if gpu is None or batch_for_shader is None or not vertices:
        return False
    shader = shader_from_builtin("UNIFORM_COLOR")
    if shader is None:
        return False
    if indices is None:
        # Interpret every three vertices as a triangle.
        indices = [(i, i + 1, i + 2) for i in range(0, len(vertices) - 2, 3)]
    try:
        batch = batch_for_shader(shader, "TRIS", {"pos": vertices}, indices=indices)
        try:
            gpu.state.blend_set("ALPHA")
        except Exception:
            pass
        try:
            gpu.state.depth_test_set("NONE")
        except Exception:
            pass
        shader.bind()
        try:
            shader.uniform_float("color", color)
        except Exception:
            pass
        batch.draw(shader)
        try:
            gpu.state.depth_test_set("LESS_EQUAL")
        except Exception:
            pass
        try:
            gpu.state.blend_set("NONE")
        except Exception:
            pass
        return True
    except Exception:
        return False
