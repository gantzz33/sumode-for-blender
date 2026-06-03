# -*- coding: utf-8 -*-
"""Enhanced 3D text helpers built from Blender native FONT objects."""

import os

try:
    import bpy
except Exception:  # pragma: no cover - unit tests import pure helpers
    bpy = None

try:
    from mathutils import Vector
except Exception:  # pragma: no cover
    Vector = None


DEFAULT_BODY = "SU Text"
DEFAULT_SIZE = 1.0
DEFAULT_CHAR_SPACING = 0.08
DEFAULT_LINE_SPACING = 1.25
DEFAULT_EXTRUDE = 0.02
DEFAULT_BEVEL_DEPTH = 0.0
DEFAULT_BOX_WIDTH = 0.0
DEFAULT_BOX_HEIGHT = 0.0
TEXT_PARENT_PROP = "su_text3d_parent"
TEXT_CHAR_PROP = "su_text3d_char"
TEXT_FRAME_PROP = "su_text3d_frame"
TEXT_ANCHOR_PROP = "su_text3d_anchor"
_FONT_PATH_BY_ID = {}
_FONT_ID_BY_PATH = {}


def decode_text_body(text):
    body = str(text if text is not None else "")
    body = body.replace("\\r\\n", "\n").replace("\\n", "\n")
    return body if body else DEFAULT_BODY


def _float_or_none(value):
    try:
        return float(str(value).strip())
    except Exception:
        return None


def non_newline_count(body):
    return sum(1 for ch in decode_text_body(body) if ch != "\n")


def parse_character_scales(text, char_count):
    """Parse per-character scale input.

    Bare values apply sequentially: ``1,1.2,0.8``.
    Indexed values are 1-based: ``2=1.5, 5:0.75``.
    Missing or invalid values fall back to 1.0.
    """
    count = max(0, int(char_count or 0))
    scales = [1.0] * count
    if not text or count <= 0:
        return scales

    next_index = 0
    raw = str(text).replace(";", ",").replace("\n", ",")
    for token in raw.split(","):
        token = token.strip()
        if not token:
            continue

        index = None
        value_text = token
        for sep in ("=", ":"):
            if sep in token:
                left, right = token.split(sep, 1)
                try:
                    index = int(left.strip()) - 1
                except Exception:
                    index = None
                value_text = right.strip()
                break

        value = _float_or_none(value_text)
        if value is None:
            continue
        value = max(0.05, min(20.0, value))

        if index is None:
            index = next_index
            next_index += 1
        if 0 <= index < count:
            scales[index] = value

    return scales


def serialize_character_scales(scales):
    out = []
    for value in scales or []:
        try:
            out.append(f"{float(value):.3f}".rstrip("0").rstrip("."))
        except Exception:
            out.append("1")
    return ",".join(out)


def _char_width_factor(ch):
    if ch in {" ", "\t"}:
        return 0.42
    if ord(ch) >= 0x2E80:
        return 1.0
    if ch in "ilI.,'`!|":
        return 0.32
    if ch in "mwMW@#%&":
        return 0.9
    if ch.isdigit():
        return 0.58
    return 0.62


def char_advance(ch, size, char_spacing=0.0):
    width = max(0.001, float(size) * _char_width_factor(ch))
    return width + float(char_spacing or 0.0)


def wrap_text_to_width(body, base_size=DEFAULT_SIZE, char_spacing=DEFAULT_CHAR_SPACING, character_scales_text="", box_width=0.0):
    """Wrap text to ``box_width`` in Blender units. Existing newlines are kept."""
    body = decode_text_body(body)
    box_width = max(0.0, float(box_width or 0.0))
    if box_width <= 0.0:
        return body

    base_size = max(0.001, float(base_size or DEFAULT_SIZE))
    char_spacing = float(char_spacing or 0.0)
    scales = parse_character_scales(character_scales_text, non_newline_count(body))
    wrapped_lines = []
    char_index = 0

    for source_line in body.split("\n"):
        current = ""
        current_width = 0.0
        last_break_pos = -1
        last_break_width = 0.0

        for ch in source_line:
            scale = scales[char_index] if char_index < len(scales) else 1.0
            advance = char_advance(ch, base_size * scale, char_spacing)
            char_index += 1

            if current and current_width + advance > box_width:
                if last_break_pos > 0:
                    wrapped_lines.append(current[:last_break_pos].rstrip())
                    current = current[last_break_pos:].lstrip()
                    current_width = max(0.0, current_width - last_break_width)
                    last_break_pos = -1
                    last_break_width = 0.0
                else:
                    wrapped_lines.append(current.rstrip())
                    current = ""
                    current_width = 0.0
            current += ch
            current_width += advance
            if ch.isspace():
                last_break_pos = len(current)
                last_break_width = current_width

        wrapped_lines.append(current.rstrip())

    return "\n".join(wrapped_lines)


def build_text_layout(body, base_size=DEFAULT_SIZE, char_spacing=DEFAULT_CHAR_SPACING, line_spacing=DEFAULT_LINE_SPACING, character_scales_text="", align_x="LEFT", box_width=0.0):
    body = wrap_text_to_width(body, base_size, char_spacing, character_scales_text, box_width=box_width)
    base_size = max(0.001, float(base_size or DEFAULT_SIZE))
    char_spacing = float(char_spacing or 0.0)
    line_spacing = max(0.001, float(line_spacing or DEFAULT_LINE_SPACING))
    align_x = str(align_x or "LEFT").upper()

    scales = parse_character_scales(character_scales_text, non_newline_count(body))
    lines = body.split("\n")
    line_entries = []
    char_index = 0
    for line_index, line in enumerate(lines):
        entries = []
        x = 0.0
        for ch in line:
            scale = scales[char_index] if char_index < len(scales) else 1.0
            size = base_size * scale
            advance = char_advance(ch, size, char_spacing)
            entries.append({
                "char": ch,
                "char_index": char_index,
                "line_index": line_index,
                "x": x,
                "y": -line_index * base_size * line_spacing,
                "size": size,
                "scale": scale,
                "advance": advance,
            })
            x += advance
            char_index += 1
        line_width = max(0.0, x - char_spacing) if entries else 0.0
        line_entries.append((line_width, entries))

    layout = []
    for line_width, entries in line_entries:
        if align_x == "CENTER":
            offset_x = -line_width * 0.5
        elif align_x == "RIGHT":
            offset_x = -line_width
        else:
            offset_x = 0.0
        for entry in entries:
            item = dict(entry)
            item["x"] += offset_x
            layout.append(item)

    return layout


def available_font_items(font_dir=None):
    """Return stable font choices for an EnumProperty.

    Blender enum callbacks need at least one item. The default item uses
    Blender's built-in font. Extra items are loaded from a directory when
    available, but the core tool still accepts an explicit font path.
    """
    global _FONT_PATH_BY_ID, _FONT_ID_BY_PATH
    _FONT_PATH_BY_ID = {'__DEFAULT__': ''}
    _FONT_ID_BY_PATH = {'': '__DEFAULT__'}
    items = [('__DEFAULT__', 'Blender Default', 'Use Blender built-in default font')]
    dirs = []
    if font_dir:
        dirs.append(str(font_dir))
    if os.name == "nt":
        dirs.append(os.path.join(os.environ.get("WINDIR", "C:\\Windows"), "Fonts"))
    else:
        dirs.extend(["/usr/share/fonts", "/Library/Fonts"])
    seen = set()
    exts = {".ttf", ".otf", ".ttc"}
    for directory in dirs:
        if not directory or not os.path.isdir(directory):
            continue
        try:
            names = sorted(os.listdir(directory))[:240]
        except Exception:
            continue
        for name in names:
            path = os.path.join(directory, name)
            ext = os.path.splitext(name)[1].lower()
            if ext not in exts or path in seen:
                continue
            seen.add(path)
            label = os.path.splitext(name)[0]
            identifier = f"FONT_{len(items):03d}"
            _FONT_PATH_BY_ID[identifier] = path
            _FONT_ID_BY_PATH[path] = identifier
            items.append((identifier, label, path))
    return items


def font_path_from_identifier(identifier):
    identifier = str(identifier or "__DEFAULT__")
    if identifier not in _FONT_PATH_BY_ID:
        available_font_items()
    if identifier in _FONT_PATH_BY_ID:
        return _FONT_PATH_BY_ID.get(identifier, "")
    return identifier if os.path.isfile(identifier) else ""


def font_identifier_from_path(path):
    path = str(path or "")
    if not path:
        return "__DEFAULT__"
    if path not in _FONT_ID_BY_PATH:
        available_font_items()
    return _FONT_ID_BY_PATH.get(path, "__DEFAULT__")


def _selected_text_parent(obj):
    if obj is None:
        return None
    try:
        if bool(obj.get(TEXT_PARENT_PROP, False)):
            return obj
    except Exception:
        pass
    parent = getattr(obj, "parent", None)
    try:
        if parent is not None and bool(parent.get(TEXT_PARENT_PROP, False)):
            return parent
    except Exception:
        pass
    return None


def find_text3d_parent(context):
    if context is None:
        return None
    active = getattr(getattr(context, "view_layer", None), "objects", None)
    active_obj = getattr(active, "active", None)
    parent = _selected_text_parent(active_obj)
    if parent is not None:
        return parent
    for obj in getattr(context, "selected_objects", []) or []:
        parent = _selected_text_parent(obj)
        if parent is not None:
            return parent
    return None


def _remove_generated_children(parent):
    if bpy is None or parent is None:
        return
    for child in list(getattr(parent, "children", []) or []):
        try:
            generated = bool(child.get(TEXT_CHAR_PROP, False)) or bool(child.get(TEXT_FRAME_PROP, False)) or bool(child.get(TEXT_ANCHOR_PROP, False))
        except Exception:
            generated = False
        if not generated:
            continue
        try:
            data = getattr(child, "data", None)
            bpy.data.objects.remove(child, do_unlink=True)
            if data is not None and getattr(data, "users", 0) == 0:
                if hasattr(bpy.data, "curves") and data.__class__.__name__.lower().endswith("curve"):
                    bpy.data.curves.remove(data)
                elif hasattr(bpy.data, "meshes") and data.__class__.__name__.lower().endswith("mesh"):
                    bpy.data.meshes.remove(data)
        except Exception:
            pass


def _set_parent_props(parent, settings):
    for key, value in (settings or {}).items():
        try:
            parent[key] = value
        except Exception:
            pass
    try:
        parent[TEXT_PARENT_PROP] = True
    except Exception:
        pass


def _settings_from_parent(parent):
    def get(name, default):
        try:
            return parent.get(name, default)
        except Exception:
            return default

    return {
        "body": get("su_text_body", DEFAULT_BODY),
        "base_size": float(get("su_text_base_size", DEFAULT_SIZE)),
        "char_spacing": float(get("su_text_char_spacing", DEFAULT_CHAR_SPACING)),
        "line_spacing": float(get("su_text_line_spacing", DEFAULT_LINE_SPACING)),
        "extrude": float(get("su_text_extrude", DEFAULT_EXTRUDE)),
        "bevel_depth": float(get("su_text_bevel_depth", DEFAULT_BEVEL_DEPTH)),
        "align_x": str(get("su_text_align_x", "LEFT")),
        "character_scales": str(get("su_text_character_scales", "")),
        "box_width": float(get("su_text_box_width", DEFAULT_BOX_WIDTH)),
        "box_height": float(get("su_text_box_height", DEFAULT_BOX_HEIGHT)),
        "font_path": str(get("su_text_font_path", "")),
    }


def normalize_text3d_selection(objects):
    """Return selected objects with any SU 3D Text child promoted to its parent."""
    out = []
    seen = set()
    for obj in objects or []:
        parent = _selected_text_parent(obj) or obj
        key = id(parent)
        if key in seen:
            continue
        seen.add(key)
        out.append(parent)
    return out


def _set_empty_display(parent, base_size):
    if parent is None:
        return
    try:
        enum_items = parent.bl_rna.properties["empty_display_type"].enum_items.keys()
    except Exception:
        enum_items = ()
    for value in ("CUBE", "PLAIN_AXES", "ARROWS"):
        if not enum_items or value in enum_items:
            try:
                parent.empty_display_type = value
                break
            except Exception:
                pass
    try:
        parent.empty_display_size = max(0.2, float(base_size or DEFAULT_SIZE))
    except Exception:
        pass


def _set_enum_attr(obj, attr_name, candidates):
    if obj is None:
        return False
    try:
        enum_items = obj.bl_rna.properties[attr_name].enum_items.keys()
    except Exception:
        enum_items = ()
    for value in candidates or ():
        if not enum_items or value in enum_items:
            try:
                setattr(obj, attr_name, value)
                return True
            except Exception:
                pass
    return False


def _load_font(font_path):
    if bpy is None or not font_path or font_path == "__DEFAULT__":
        return None
    try:
        if os.path.isfile(font_path):
            return bpy.data.fonts.load(font_path, check_existing=True)
    except Exception:
        return None
    return None


def _make_frame_curve(context, parent, width, height, base_size):
    width = float(width or 0.0)
    height = float(height or 0.0)
    if width <= 0.0 and height <= 0.0:
        return
    if width <= 0.0:
        width = max(base_size, base_size * 4.0)
    if height <= 0.0:
        height = max(base_size, base_size * 2.0)

    curve = bpy.data.curves.new("SU_Text3D_Box_Frame", type='CURVE')
    curve.dimensions = '3D'
    curve.resolution_u = 1
    try:
        curve.bevel_depth = max(0.002, base_size * 0.006)
    except Exception:
        pass
    sp = curve.splines.new('POLY')
    sp.points.add(4)
    pts = [(0, 0, 0, 1), (width, 0, 0, 1), (width, -height, 0, 1), (0, -height, 0, 1), (0, 0, 0, 1)]
    for pnt, co in zip(sp.points, pts):
        pnt.co = co
    obj = bpy.data.objects.new("SU_Text3D_Box_Frame", curve)
    context.collection.objects.link(obj)
    obj.parent = parent
    obj[TEXT_FRAME_PROP] = True

    anchor_size = max(0.08, base_size * 0.12)
    for idx, (x, y) in enumerate(((0, 0), (width, 0), (width, -height), (0, -height))):
        anchor = bpy.data.objects.new(f"SU_Text3D_Box_Anchor_{idx + 1}", None)
        context.collection.objects.link(anchor)
        anchor.parent = parent
        anchor.location = (float(x), float(y), 0.0)
        _set_empty_display(anchor, anchor_size)
        try:
            anchor.empty_display_type = 'CUBE'
            anchor.empty_display_size = anchor_size
        except Exception:
            pass
        anchor[TEXT_ANCHOR_PROP] = True
        anchor["su_text3d_anchor_index"] = idx


def _make_snap_points(context, parent, layout, width, height, base_size):
    points = [(0.0, 0.0, 0.0)]
    width = float(width or 0.0)
    height = float(height or 0.0)

    if width > 0.0 or height > 0.0:
        if width <= 0.0:
            width = max(base_size, base_size * 4.0)
        if height <= 0.0:
            height = max(base_size, base_size * 2.0)
        points.extend([
            (0.0, 0.0, 0.0),
            (width, 0.0, 0.0),
            (width, -height, 0.0),
            (0.0, -height, 0.0),
            (width * 0.5, 0.0, 0.0),
            (width, -height * 0.5, 0.0),
            (width * 0.5, -height, 0.0),
            (0.0, -height * 0.5, 0.0),
        ])
    elif layout:
        xs = [float(item["x"]) for item in layout]
        ys = [float(item["y"]) for item in layout]
        max_xs = [float(item["x"]) + max(0.001, float(item["advance"])) for item in layout]
        min_x = min(xs)
        max_x = max(max_xs)
        min_y = min(ys) - base_size
        max_y = max(ys)
        points.extend([
            (min_x, max_y, 0.0),
            (max_x, max_y, 0.0),
            (max_x, min_y, 0.0),
            (min_x, min_y, 0.0),
            ((min_x + max_x) * 0.5, (min_y + max_y) * 0.5, 0.0),
        ])

    # Preserve order but remove duplicates.
    deduped = []
    seen = set()
    for p in points:
        key = tuple(round(float(c), 6) for c in p)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(tuple(float(c) for c in p))

    mesh = bpy.data.meshes.new("SU_Text3D_Snap_Points_Mesh")
    mesh.from_pydata(deduped, [], [])
    mesh.update()
    obj = bpy.data.objects.new("SU_Text3D_Snap_Points", mesh)
    context.collection.objects.link(obj)
    obj.parent = parent
    obj[TEXT_ANCHOR_PROP] = True
    obj["su_text3d_snap_points"] = True
    try:
        obj.hide_render = True
    except Exception:
        pass


def create_or_update_text3d(context, parent=None, location=None, body=DEFAULT_BODY, base_size=DEFAULT_SIZE, char_spacing=DEFAULT_CHAR_SPACING, line_spacing=DEFAULT_LINE_SPACING, extrude=DEFAULT_EXTRUDE, bevel_depth=DEFAULT_BEVEL_DEPTH, align_x="LEFT", character_scales="", box_width=DEFAULT_BOX_WIDTH, box_height=DEFAULT_BOX_HEIGHT, font_path=""):
    if bpy is None:
        return False, None, "Blender Python API is unavailable"
    if context is None:
        return False, None, "Blender context is unavailable"

    body = decode_text_body(body)
    char_count = non_newline_count(body)
    scales = parse_character_scales(character_scales, char_count)
    character_scales = serialize_character_scales(scales)
    base_size = max(0.001, float(base_size or DEFAULT_SIZE))
    box_width = max(0.0, float(box_width or 0.0))
    box_height = max(0.0, float(box_height or 0.0))
    font_path = "" if font_path == "__DEFAULT__" else str(font_path or "")
    settings = {
        "su_text_body": body,
        "su_text_base_size": base_size,
        "su_text_char_spacing": float(char_spacing),
        "su_text_line_spacing": float(line_spacing),
        "su_text_extrude": float(extrude),
        "su_text_bevel_depth": float(bevel_depth),
        "su_text_align_x": str(align_x or "LEFT").upper(),
        "su_text_character_scales": character_scales,
        "su_text_box_width": box_width,
        "su_text_box_height": box_height,
        "su_text_font_path": font_path,
    }

    if parent is None:
        parent = bpy.data.objects.new("SU_3D_Text", None)
        _set_empty_display(parent, base_size)
        if location is None:
            try:
                location = context.scene.cursor.location.copy()
            except Exception:
                location = (0.0, 0.0, 0.0)
        parent.location = location
        context.collection.objects.link(parent)
    else:
        _set_empty_display(parent, base_size)
    _set_parent_props(parent, settings)
    _remove_generated_children(parent)

    font = _load_font(font_path)
    layout = build_text_layout(body, base_size, char_spacing, line_spacing, character_scales, align_x=align_x, box_width=box_width)
    for item in layout:
        curve = bpy.data.curves.new(f"SU_Text3D_Char_{item['char_index'] + 1:03d}", type='FONT')
        curve.body = item["char"]
        curve.size = float(item["size"])
        _set_enum_attr(curve, "align_x", ("LEFT", "CENTER", "RIGHT"))
        _set_enum_attr(curve, "align_y", ("BOTTOM_BASELINE", "BASELINE", "BOTTOM", "CENTER", "TOP_BASELINE"))
        curve.extrude = float(extrude)
        curve.bevel_depth = float(bevel_depth)
        if font is not None:
            try:
                curve.font = font
            except Exception:
                pass
        obj = bpy.data.objects.new(f"SU_Text3D_{item['char_index'] + 1:03d}_{item['char']}", curve)
        context.collection.objects.link(obj)
        obj.parent = parent
        obj.location = (float(item["x"]), float(item["y"]), 0.0)
        obj[TEXT_CHAR_PROP] = True
        obj["su_text3d_char_index"] = int(item["char_index"])
        obj["su_text3d_char_scale"] = float(item["scale"])

    _make_frame_curve(context, parent, box_width, box_height, base_size)
    _make_snap_points(context, parent, layout, box_width, box_height, base_size)

    try:
        bpy.ops.object.select_all(action='DESELECT')
        parent.select_set(True)
        context.view_layer.objects.active = parent
    except Exception:
        pass
    return True, parent, ""


def update_selected_text3d(context, **settings):
    parent = find_text3d_parent(context)
    if parent is None:
        return False, None, "Please select an SU 3D Text object first"
    current = _settings_from_parent(parent)
    current.update({key: value for key, value in settings.items() if value is not None})
    return create_or_update_text3d(context, parent=parent, **current)


def set_selected_character_scale(context, char_index=None, scale=1.0):
    parent = find_text3d_parent(context)
    if parent is None:
        return False, None, "Please select an SU 3D Text character or parent first"
    if char_index is None:
        active = getattr(getattr(context, "view_layer", None), "objects", None)
        active_obj = getattr(active, "active", None)
        try:
            if active_obj is not None and bool(active_obj.get(TEXT_CHAR_PROP, False)):
                char_index = int(active_obj.get("su_text3d_char_index", -1))
        except Exception:
            char_index = None
    if char_index is None or int(char_index) < 0:
        return False, None, "Please select a character or provide a character index"

    current = _settings_from_parent(parent)
    count = non_newline_count(current["body"])
    scales = parse_character_scales(current["character_scales"], count)
    idx = int(char_index)
    if idx >= count:
        return False, None, "Character index is out of range"
    scales[idx] = max(0.05, min(20.0, float(scale)))
    current["character_scales"] = serialize_character_scales(scales)
    return create_or_update_text3d(context, parent=parent, **current)
