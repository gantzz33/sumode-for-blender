# DEV Phase 1.2.4 - Push/Pull Hole and Split-Face Fixes

本轮根据 v1.2.3 实测反馈继续修复推拉工具：

1. 分割立方体侧面后，局部外推产生侧面多余竖向共面线：
   - 新增 `_dissolve_coplanar_artifact_edges()`，只清理两侧相邻面已经共面的非边界 artifact edge。
   - 不清理模型轮廓边，也不清理真实折角边。

2. 分割立方体侧面先下方外推、再上方内推时，上方多出 3 个矩形面：
   - 完整 shell face 的内推重新优先走 move-shell-face 路径，而不是局部 extrude 路径。
   - 这样不会新增重复侧板，更接近 SketchUp 在实体外表面上的推拉语义。

3. 矩形 / 三角形偏移后贯穿挖洞，底面布线改善但洞没有真正打开：
   - 新增 `_cleanup_through_hole_caps()`。
   - 贯穿完成后，强制删除前后洞口平面内、位于内环 footprint 里的 cap face。
   - 保留等顶点数环带 quad 重建，继续避免底面乱线。

4. 工作区启动错误：
   - v1.2.5 不再在 register / timer / load_post 阶段调用 `bpy.ops.workspace.add()`。
   - 避免 Blender 4.5 中 `WORKSPACE_OT_add invalid operator call`。
   - 工作区创建改为用户点击 SU 面板里的“进入 SU Modeling 工作区”时显式执行。

5. SketchUp 双击重复推拉：
   - Push/Pull 工具支持双击目标面，重复上一次推拉距离。

测试：

```text
Ran 32 tests
OK
```
