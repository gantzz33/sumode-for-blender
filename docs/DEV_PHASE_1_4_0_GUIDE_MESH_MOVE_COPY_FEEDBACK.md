# DEV PHASE 1.4.0 - Mesh Guides + Move Copy Feedback

## 目标

修复 v1.3.9 中用户反馈的两个问题，并继续优化 Move Copy：

1. 新建参考线日志显示 `visible_get=True`，但视图中仍不可见；用户看到的仍像虚线预览。
2. Move 复制模式拖拽时 HUD 需要实时显示复制距离。
3. Move 复制模式下，被复制几何体自身的特殊点需要参与复制吸附推理。

## 参考线显示修复

Curve / dashed / wire 参考线在部分 Blender 视图配置下不可靠，所以 v1.4.0 改为：

- 新建参考线直接创建为 `MESH` 对象；
- Mesh 参考线是带极细厚度的灰色长条，有真实面片；
- `hide_render=True`，不参与最终渲染；
- `show_in_front=True`，优先显示；
- 旧 Curve 参考线可通过“刷新参考线实线显示”转换为 Mesh 显示；
- Snap 仍然使用 Guide 的逻辑起点/终点，不使用 Mesh 显示几何的顶点，以避免错误吸附。

## Move Copy 优化

- Copy 模式拖拽时，HUD 实时显示 `复制距离`；普通移动显示 `移动距离`。
- Copy 模式下新增“复制源特殊点”推理：
  - 选中物体的顶点、边中点、原点、包围盒中心会作为移动源 anchor；
  - 当 ghost copy 的特殊点靠近鼠标且目标对象有 snap 命中时，自动调整 delta，使该源特殊点吸附到目标 snap；
  - overlay 会显示复制源特殊点标签，方便判断当前用哪个点在吸附。

## 验证

- `python -m compileall su_modeling_mode`
- `python su_modeling_mode/tests/run_tests.py`
