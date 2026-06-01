# DEV PHASE 1.5.10 - Push/Pull SU Probe Parity

本阶段基于用户提供的 SketchUp Push/Pull 诊断日志、最终模型截图和 1-9 号操作描述继续修正 Blender 插件的推拉语义。

## 对齐的 SU 行为

1. 普通推拉：实体外壳面默认移动面并拉伸相邻侧面，不保留起始分段。
2. Ctrl 推拉：Ctrl 是切换式复制/分段模式，保留起始面并生成分段线。
3. 双击推拉：重复上一次推拉距离，适用于数字输入后的快速重复。
4. 参考面对齐：将移动面沿当前法线对齐到另一个平行参考面。
5. 贯穿开洞：反向推过背面时锁定到背面并切洞。
6. 偏移外环推拉：矩形/圆形 offset 后，外部环形区域作为一个整体推拉。

## 关键改动

- `tools/pushpull_tool.py`
  - 新增 `su_pushpull_copy_mode` WindowManager 状态。
  - Ctrl/Option-like copy mode 从“按住”改为“点击切换”。
  - 修复双击事件路由，确保 Push/Pull 能收到 `DOUBLE_CLICK`。
  - 参考吸附只接受平行面，并使用命中点所在平面坐标。
  - 贯穿吸附支持 overshoot clamp。

- `tools/base_tool.py`
  - 将 `LEFTMOUSE DOUBLE_CLICK` 转发给工具的 `on_confirm()`。

- `core/pushpull_ops.py` / `core/pushpull_kernel.py`
  - 将 `ctrl_copy` 传入 topology backend，不再只在路由层改变 backend。

- `core/mesh_ops.py`
  - `push_pull_face(..., ctrl_copy=False)` 支持 Ctrl copy 语义。
  - Ctrl copy 跳过 shell-face translation，改走 preserve-start-face extrusion。
  - 新增 planar annular band collector，用于 offset rectangle/circle outer-face Push/Pull。
  - 新增 multi-face region extrusion path，解决外环只推一个段的问题。

- `core/pushpull_intent.py`
  - through-hole 判断支持反向推过背面的 overshoot。

## 测试

```text
python3 -m compileall -q .
PYTHONPATH=/mnt/data python3 su_v1_6_0/tests/run_tests.py
Ran 42 tests
OK
```

GUI 交互仍需在 Blender 中实测，重点场景：Ctrl 分段推拉、双击重复、参考面对齐、矩形/圆形 offset 外环整体推拉、三角/矩形/圆形 offset 贯穿开洞。
