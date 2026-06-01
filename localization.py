# su_modeling_mode/localization.py

import bpy

# 将中文字典单独提取出来
zh_dict = {
    ("*", "SU Modeling Mode"): "SU 建模模式",
    ("*", "Toggle SU Mode"): "切换 SU 模式",
    ("*", "Enter SU Modeling Mode"): "进入 SU 建模模式",
    ("*", "Exit SU Modeling Mode"): "退出 SU 建模模式",
    ("*", "Status: Active"): "状态: 已激活",
    ("*", "Current Tool: Select"): "当前工具: 选择",
    ("*", "SU Mode"): "SU 模式", 
}

# 同时绑定 zh_CN 和 zh_HANS，防范版本差异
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
    bpy.app.translations.unregister(__name__)