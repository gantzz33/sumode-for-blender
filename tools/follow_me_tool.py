# -*- coding: utf-8 -*-
"""SU-style Follow Me tool backed by Blender Curve bevel geometry."""

import bpy
from mathutils import Vector
from bpy_extras.view3d_utils import region_2d_to_origin_3d, region_2d_to_vector_3d

from .base_tool import SUBaseTool
from ..core.overlay_renderer import GhostRenderer
from ..core.hud import draw_measurement_hud, HUD_DISTANCE_COLOR
from ..core.follow_me_ops import collect_selected_path, create_follow_me_sweep
try:
    from ..core import interaction_logger
except Exception:
    interaction_logger = None
try:
    from ..preferences import format_length_value
except Exception:
    format_length_value = None


def _tr(text):
    source = str(text)
    try:
        translated = bpy.app.translations.pgettext_iface(source)
        if translated != source:
            return translated
    except Exception:
        pass
    try:
        prefs = getattr(getattr(bpy.context, "preferences", None), "view", None)
        language = str(getattr(prefs, "language", "") or "")
        translate_interface = bool(getattr(prefs, "use_translate_interface", True))
        if translate_interface and language.startswith("zh"):
            from ..localization import zh_dict
            return zh_dict.get(("*", source), source)
    except Exception:
        pass
    return source


def _tr_format(text, **kwargs):
    try:
        return _tr(text).format(**kwargs)
    except Exception:
        return str(text).format(**kwargs)


class SUFollowMeTool(SUBaseTool):
    bl_idname = "su_mode.follow_me_tool"
    bl_label = "SU Follow Me Tool"

    def _event_payload(self, event):
        if interaction_logger is not None:
            try:
                return interaction_logger.event_payload(event)
            except Exception:
                pass
        payload = {}
        for name in ("type", "value", "ctrl", "shift", "alt", "oskey", "mouse_region_x", "mouse_region_y"):
            try:
                payload[name] = getattr(event, name)
            except Exception:
                pass
        return payload

    def _log(self, context, action, data=None):
        if interaction_logger is None:
            return
        try:
            interaction_logger.log(context, "follow_me_tool", action, data or {})
        except Exception:
            pass

    def _selected_names(self, context):
        return [getattr(obj, "name", "") for obj in (getattr(context, "selected_objects", []) or []) if obj is not None]

    def _path_payload(self):
        return {
            "path_point_count": len(self.path_points or []),
            "path_cyclic": bool(self.path_cyclic),
            "path_error": self.path_error or "",
            "path_length": self._path_length() if getattr(self, "path_points", None) else 0.0,
        }

    def _set_status(self, context):
        if self.path_error:
            context.workspace.status_text_set(_tr("Follow Me: select a continuous path first"))
        else:
            context.workspace.status_text_set(_tr("Follow Me: click a face profile to sweep along the selected path"))

    def _refresh_path_excluding(self, context, obj):
        points, cyclic, error = collect_selected_path(context, exclude_objects={obj} if obj is not None else None)
        if not error:
            self.path_points = points
            self.path_cyclic = cyclic
            self.path_error = ""
            self._log(context, "path_recollected", {
                **self._path_payload(),
                "excluded_object": getattr(obj, "name", "") if obj is not None else "",
            })
            return True
        self._log(context, "path_recollect_failed", {
            "excluded_object": getattr(obj, "name", "") if obj is not None else "",
            "path_error": error,
        })
        return False

    def on_invoke(self, context, event):
        self.renderer = GhostRenderer()
        self.path_points, self.path_cyclic, self.path_error = collect_selected_path(context)
        self.mouse_x = getattr(event, "mouse_region_x", 40)
        self.mouse_y = getattr(event, "mouse_region_y", 80)
        self.hover_obj = None
        self.hover_face_index = -1
        self.hover_loc = None
        self._log(context, "invoke", {
            "event": self._event_payload(event),
            "selected_objects": self._selected_names(context),
            **self._path_payload(),
        })
        if self.path_error:
            self.report({'WARNING'}, _tr(self.path_error))
        self._set_status(context)
        self._redraw(context)
        return True

    def _redraw(self, context):
        try:
            if context.area:
                context.area.tag_redraw()
            for area in context.screen.areas:
                if area.type == 'VIEW_3D':
                    area.tag_redraw()
        except Exception:
            pass

    def _ray_cast_face(self, context, event):
        mouse = (event.mouse_region_x, event.mouse_region_y)
        origin = region_2d_to_origin_3d(context.region, context.region_data, mouse)
        direction = region_2d_to_vector_3d(context.region, context.region_data, mouse).normalized()
        depsgraph = context.evaluated_depsgraph_get()
        try:
            hit, loc, normal, index, obj, matrix = context.scene.ray_cast(depsgraph, origin, direction)
        except Exception:
            return None, -1, None
        if not hit or obj is None or getattr(obj, "type", None) != 'MESH' or index < 0:
            return None, -1, None
        return obj, int(index), Vector(loc)

    def _path_length(self):
        total = 0.0
        pts = [Vector(p) for p in self.path_points or []]
        for i in range(len(pts) - 1):
            total += (pts[i + 1] - pts[i]).length
        if self.path_cyclic and len(pts) > 2:
            total += (pts[0] - pts[-1]).length
        return total

    def on_modal(self, context, event):
        if event.type == "MOUSEMOVE":
            self.mouse_x = getattr(event, "mouse_region_x", self.mouse_x)
            self.mouse_y = getattr(event, "mouse_region_y", self.mouse_y)
            prev_obj = self.hover_obj
            prev_face = self.hover_face_index
            self.hover_obj, self.hover_face_index, self.hover_loc = self._ray_cast_face(context, event)
            if self.hover_obj != prev_obj or self.hover_face_index != prev_face:
                self._log(context, "hover_face", {
                    "object": getattr(self.hover_obj, "name", "") if self.hover_obj is not None else "",
                    "face_index": self.hover_face_index,
                    "has_profile": self.hover_obj is not None and self.hover_face_index >= 0,
                })
            self._redraw(context)
        return {'RUNNING_MODAL'}

    def on_confirm(self, context, event):
        obj, face_index, loc = self._ray_cast_face(context, event)
        if obj is None or face_index < 0:
            self._log(context, "confirm_no_face", {"event": self._event_payload(event)})
            self.report({'WARNING'}, _tr("Follow Me: click a mesh face as the profile"))
            return False
        self._log(context, "confirm_profile", {
            "event": self._event_payload(event),
            "object": getattr(obj, "name", ""),
            "face_index": face_index,
            **self._path_payload(),
        })
        if self.path_error or obj in (getattr(context, "selected_objects", []) or []):
            self._refresh_path_excluding(context, obj)
        if self.path_error:
            self._set_status(context)
            self.report({'WARNING'}, _tr(self.path_error))
            return False
        ok, result, msg = create_follow_me_sweep(
            context,
            self.path_points,
            self.path_cyclic,
            obj,
            face_index,
            convert_to_mesh=True,
        )
        if not ok:
            self._log(context, "sweep_failed", {
                "message": msg,
                "object": getattr(obj, "name", ""),
                "face_index": face_index,
                **self._path_payload(),
            })
            self.report({'ERROR'}, _tr_format("Follow Me failed: {msg}", msg=_tr(msg)))
            return False
        self._log(context, "sweep_success", {
            "result": getattr(result, "name", ""),
            "object": getattr(obj, "name", ""),
            "face_index": face_index,
            **self._path_payload(),
        })
        self.report({'INFO'}, _tr("Follow Me sweep created"))
        return True

    def on_cancel(self, context, event):
        self._log(context, "cancel", {"event": self._event_payload(event), **self._path_payload()})

    def draw_overlay_3d(self, context):
        if not hasattr(self, "renderer"):
            return
        if self.path_points:
            points = [Vector(p) for p in self.path_points]
            self.renderer.draw_2d_lines(points, color=(0.0, 0.85, 1.0, 1.0), line_width=3.0)
            if self.path_cyclic and len(points) > 2:
                self.renderer.draw_2d_lines([points[-1], points[0]], color=(0.0, 0.85, 1.0, 1.0), line_width=3.0)
        if self.hover_loc is not None:
            p = Vector(self.hover_loc)
            s = max(0.04, self._path_length() * 0.01)
            self.renderer.draw_2d_lines([p + Vector((-s, 0, 0)), p + Vector((s, 0, 0))], color=(1.0, 0.85, 0.1, 1.0), line_width=3.0)
            self.renderer.draw_2d_lines([p + Vector((0, -s, 0)), p + Vector((0, s, 0))], color=(1.0, 0.85, 0.1, 1.0), line_width=3.0)

    def draw_overlay_2d(self, context):
        if not hasattr(self, "renderer"):
            return
        length = self._path_length()
        value = format_length_value(length, context, precision=0) if format_length_value else f"{length * 1000.0:.0f}mm"
        state = _tr("profile ready") if self.hover_obj is not None else _tr("click profile face")
        draw_measurement_hud(
            self.renderer,
            _tr("Follow Me Path"),
            value,
            _tr_format("segments: {count}", count=max(0, len(self.path_points) - 1)),
            _tr("closed path") if self.path_cyclic else _tr("open path"),
            state,
            value_color=HUD_DISTANCE_COLOR,
        )


def register():
    bpy.utils.register_class(SUFollowMeTool)


def unregister():
    bpy.utils.unregister_class(SUFollowMeTool)
