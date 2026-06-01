# DEV PHASE 1.3.3 - Move Ctrl Toggle Diagnostics

## 目标

本阶段集中修复 Move 工具复制模式无法被 Ctrl 激活的问题，并增加吸附点颜色反馈与操作记录工具，方便现场测试后回传日志继续定位。

## 变更

### Move Ctrl 切换

- 保留 modal 内 Ctrl 上升沿检测。
- 新增 `su_mode.move_toggle_copy_mode` 专用 Operator。
- 为 3D View 注册 `LEFT_CTRL` / `RIGHT_CTRL` PRESS keymap 作为兜底。
- Move 工具维护当前实例引用，专用 Operator 只在 SU Mode 开启且当前工具为 Move 时生效。
- 增加 0.16s 去抖，避免 modal 与 keymap 同时收到一次 Ctrl 导致双重切换。

### HUD / Cursor 反馈

- 复制模式开启后继续显示 HUD “+ 复制模式”。
- 鼠标附近继续显示 “+”。
- 继续尝试使用 Blender 支持的 modal cursor 进行辅助反馈。

### 吸附点颜色

- 顶点 / 曲线点 / 参考点：绿色。
- 边中点：红色。
- 边上点 / 参考线：青色。
- 面中心 / 原点 / 包围盒中心：黄色。

### 操作记录工具

新增 `core/interaction_logger.py`：

- 面板中增加“操作记录 / 调试”。
- 支持开启 / 关闭日志。
- 支持清空日志。
- 日志默认写入 Blender 临时目录：`su_modeling_mode_interaction_log.jsonl`。
- 记录 Move 工具事件、Ctrl 事件、copy_mode 切换、吸附命中变化、移动提交、复制提交、`*n` / `/n` 阵列提交等信息。

## 验证

- `python -m compileall su_modeling_mode`
- `python tests/run_tests.py`
- 现有 42 个单元测试全部通过。

## 现场测试重点

1. 开启“操作记录 / 调试”。
2. 激活 SU Mode。
3. 选中对象并激活 Move 工具。
4. 按一次 Ctrl，检查 HUD 是否出现 “+ 复制模式”。
5. 再按一次 Ctrl，检查是否恢复普通移动。
6. 吸附顶点与中点，检查颜色是否分别为绿色 / 红色。
7. 如 Ctrl 仍无效，回传 `su_modeling_mode_interaction_log.jsonl`。
