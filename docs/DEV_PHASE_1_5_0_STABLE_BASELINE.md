# DEV PHASE 1.5.0 - Stable Baseline Cleanup

本阶段不新增建模内核能力，重点做稳定基线整理。

## 完成内容

- 清理工具 UI / HUD 中暴露的内部版本号。
- 修复选择工具 HUD 中残留的 “V6” 显示。
- 新增 `core.hud` 统一 HUD 辅助层，默认沿用 Move 工具的文字位置、字号和颜色。
- Guide / Flip / Select / PushPull 的 HUD 输出改为统一辅助层。
- PushPull 只调整 HUD 外观层，不改推拉内核、拓扑、Mesh 或 Push/Pull Kernel 路由。
- 移除历史备份文件 `tools/move_tool.py.bak`，避免打包混入旧代码。
- 插件版本更新到 1.5.0。

## 原则

- Move 工具 HUD 作为统一风格基准。
- PushPull 工具现阶段稳定性优先，只做外观统一，不触碰内核路径。
- 后续新增工具优先复用 `core.hud` 和统一吸附候选结构。
