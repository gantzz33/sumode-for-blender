# su_modeling_mode/core/overlay_renderer.py

import bpy
import blf
from mathutils import Vector

from .gpu_compat import shader_from_builtin, draw_polyline_2d, draw_filled_triangles

class GhostRenderer:
    """负责将虚拟数据渲染到屏幕上 (虚影与 HUD 文本)"""
    def __init__(self):
        self.shader = shader_from_builtin('UNIFORM_COLOR')

    def draw_2d_lines(self, vertices, color=(1.0, 0.7, 0.0, 1.0), line_width=2.0):
        """绘制 3D 空间中的线框"""
        if len(vertices) < 2: return

        indices = [(i, i + 1) for i in range(len(vertices) - 1)]
        indices.append((len(vertices) - 1, 0))

        if self.shader is None:
            self.shader = shader_from_builtin('UNIFORM_COLOR')
        if self.shader is None:
            return
        draw_polyline_2d(vertices, indices=indices, color=color, line_width=line_width)

    def draw_dashed_line(self, start, end, color=(0.7, 0.7, 1.0, 1.0), line_width=2.0, dash_count=96):
        """绘制 3D 虚线，用于 SU 参考线预览。

        这里按世界坐标拆成若干短线段再画，避免依赖 Blender 主题或线型设置。
        """
        start = Vector(start)
        end = Vector(end)
        delta = end - start
        length = delta.length
        if length <= 1e-9:
            return
        direction = delta.normalized()
        count = max(1, min(int(dash_count), 240))
        period = length / float(count)
        dash_len = period * 0.58
        distance = 0.0
        while distance < length - 1e-9:
            a = start + direction * distance
            b = start + direction * min(distance + dash_len, length)
            self.draw_2d_lines([a, b], color=color, line_width=line_width)
            distance += period



    def draw_filled_quad(self, vertices, color=(1.0, 1.0, 1.0, 0.18)):
        """绘制 3D 半透明四边形，用于 SU Flip 平面预览。"""
        if len(vertices) != 4:
            return
        indices = [(0, 1, 2), (0, 2, 3)]
        draw_filled_triangles(vertices, indices=indices, color=color)

    def draw_text(self, text, x=30, y=30, font_size=20, color=(1.0, 1.0, 1.0, 1.0)):
        """在屏幕左下角绘制 HUD 文本"""
        font_id = 0

        # ==========================================
        # 【致命 BUG 修复】：Blender 4.x 已经移除了 dpi 参数，只保留 font_id 和 size
        # ==========================================
        try:
            # 兼容 Blender 4.x 最新 API
            blf.size(font_id, font_size)
        except TypeError:
            # 向下兼容老版本 Blender 3.x
            blf.size(font_id, font_size, 72)

        blf.color(font_id, *color)
        blf.position(font_id, x, y, 0)
        blf.draw(font_id, text)
