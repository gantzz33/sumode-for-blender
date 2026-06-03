# su_modeling_mode/localization.py
# -*- coding: utf-8 -*-

import bpy


zh_dict = {
    ("*", "SU Modeling Mode"): "SU 建模模式",
    ("*", "Toggle SU Mode"): "切换 SU 模式",
    ("*", "Enter SU Modeling Mode"): "进入 SU 建模模式",
    ("*", "Exit SU Modeling Mode"): "退出 SU 建模模式",
    ("*", "Status: Active"): "状态：已启用",
    ("*", "Current Tool: Select"): "当前工具：选择",
    ("*", "SU Mode"): "SU 模式",

    ("*", "Follow Me"): "路径跟随",
    ("*", "Follow Me Path"): "路径跟随",
    ("*", "SU Follow Me Tool"): "SU 路径跟随工具",
    ("*", "Follow Me: select a continuous path first"): "路径跟随：请先选择一条连续路径",
    ("*", "Follow Me: click a face profile to sweep along the selected path"): "路径跟随：点击一个面作为截面并沿所选路径扫掠",
    ("*", "Follow Me: click a mesh face as the profile"): "路径跟随：请点击一个网格面作为截面",
    ("*", "Follow Me failed: {msg}"): "路径跟随失败：{msg}",
    ("*", "Follow Me sweep created"): "路径跟随已创建",
    ("*", "segments: {count}"): "段数：{count}",
    ("*", "closed path"): "闭合路径",
    ("*", "open path"): "开放路径",
    ("*", "profile ready"): "截面就绪",
    ("*", "click profile face"): "点击截面面",
    ("*", "Blender context is unavailable"): "Blender 上下文不可用",
    ("*", "Please select a continuous path before using Follow Me"): "使用路径跟随前，请先选择一条连续路径",
    ("*", "Blender Python API is unavailable"): "Blender Python API 不可用",
    ("*", "Path is too short"): "路径过短",
    ("*", "Invalid profile face"): "无效的截面面",
    ("*", "Profile must be a face"): "截面必须是一个面",
    ("*", "Profile face normal is invalid"): "截面法线无效",
    ("*", "Profile edge is too short"): "截面边过短",

    ("*", "SU 3D Text Tool"): "SU 3D文字工具",
    ("*", "Edit SU 3D Text"): "编辑 SU 3D文字",
    ("*", "Set SU 3D Text Character Size"): "设置 SU 3D文字单字大小",
    ("*", "Create enhanced 3D text using Blender native text objects"): "使用 Blender 原生文字对象创建增强 3D 文字",
    ("*", "Edit selected enhanced SU 3D text"): "编辑选中的增强 SU 3D 文字",
    ("*", "Set scale for a selected character in enhanced SU 3D text"): "设置增强 SU 3D 文字中单个字符的大小倍率",
    ("*", "Blender Python API is unavailable"): "Blender Python API 不可用",
    ("*", "Blender context is unavailable"): "Blender 上下文不可用",
    ("*", "Please select an SU 3D Text object first"): "请先选择一个 SU 3D 文字对象",
    ("*", "Please select an SU 3D Text character or parent first"): "请先选择 SU 3D 文字父级或其中一个字符",
    ("*", "Please select a character or provide a character index"): "请选择一个字符或提供字符序号",
    ("*", "Character index is out of range"): "字符序号超出范围",
}


translations_dict = {
    "zh_CN": zh_dict,
    "zh_HANS": zh_dict,
}


def register():
    try:
        bpy.app.translations.register(__name__, translations_dict)
    except ValueError:
        pass


def unregister():
    try:
        bpy.app.translations.unregister(__name__)
    except RuntimeError:
        pass
