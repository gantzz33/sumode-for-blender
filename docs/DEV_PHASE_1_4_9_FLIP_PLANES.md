# DEV PHASE 1.4.9 - SU Flip Planes

## 目标

基于 SketchUp 原生 Flip 工具截图与自动记录日志，完善 Blender SU Modeling Mode 的镜像/翻转工具。

## 本版改动

- Flip 工具从轴线提示升级为三张半透明彩色翻转面：
  - 红色 X 翻转面
  - 绿色 Y 翻转面
  - 蓝色 Z 翻转面
- 翻转面以选中对象包围盒中心为 pivot。
- 翻转面大小会随视图距离动态放大，避免视角拉远后难以点击。
- 鼠标悬停翻转面时高亮该面。
- 单击当前高亮面执行一次性镜像/翻转。
- Ctrl 单击式切换复制翻转模式，并在鼠标旁显示 `+`。
- Alt 切换世界轴 / 对象本地轴。
- X/Y/Z 与方向键支持锁定翻转轴。
- 继续使用矩阵反射执行一次性变换，不暴露 Blender Mirror Modifier。

## SU 观察结论

- SU 激活 Flip 后显示三张红/绿/蓝半透明平面，而不是普通轴线。
- 平面会随视角拉远而放大，保持可操作性。
- 日志显示 SU 的翻转结果主要表现为 Group/Component transformation 的单轴负向矩阵，如 `xaxis = -1` 或 `zaxis = -1`，符合一次性对象级 Flip 行为。

## 验证

- `python -m compileall su_modeling_mode`
- `python su_modeling_mode/tests/run_tests.py`
