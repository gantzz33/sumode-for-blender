# DEV_PHASE_1 - Phase 1 状态更新

> v1.1.4：Phase 1 已完成。Push/Pull 工具复杂拓扑 bug 已统一标记到 `docs/KNOWN_ISSUES.md`，后续进入 Phase 1.2 专项重构。

---

# SU Modeling Mode v1.1 Phase 1 开发说明

## 阶段定位

Phase 1 的目标是完成架构地基重构，而不是大规模重写现有建模工具。

本版本重点完成：

1. 清理缓存与目录结构。
2. 将调试/实验工具移动到 `debug/`。
3. 新增 `workspace/`，提供 “SU Modeling” 工作区创建与切换入口。
4. 新增 `core/fsm.py`，作为 Modal 工具显式状态机基础。
5. 新增 `ops/transaction.py`，作为 Undo / Rollback / BMesh 释放的事务安全层。
6. 新增 `tests/`，支持基础自动化测试。
7. 保持主要正式工具原有可用性，避免破坏现有用户流程。

## 当前目录变化

新增目录：

```text
workspace/
ops/
tests/
docs/
debug/
icons/
```

移动到 `debug/` 的文件：

```text
snap_settings_tool.py
snap_test_tool.py
snap_line_tool.py
snap_rectangle_tool.py
snap_circle_tool.py
snap_arc_tool.py
snap_move_tool.py
snap_pushpull_ref_tool.py
line_tool_topology.py
nap_rectangle_tool.py
```

正式工具仍在 `tools/` 中注册。

## SU Modeling 工作区

入口：

```text
View3D > Sidebar > SU Mode > 创建 / 进入 SU Modeling 工作区
```

底层 Operator：

```text
su_mode.switch_workspace
```

相关文件：

```text
workspace/create_workspace.py
workspace/su_viewport_style.py
workspace/su_keymap.py
```

Phase 1 中 `su_keymap.py` 暂不注册全局快捷键，仍然使用已有 `core/event_router.py` 在 SU Mode 开启时接管快捷键，避免污染 Blender 默认按键。

## FSM 状态机

新增文件：

```text
core/fsm.py
```

基础状态：

```text
IDLE
HOVER
FIRST_CLICK
FIRST_POINT_SET
PREVIEW
DRAGGING
TYPING
CONFIRMING
CANCELLED
ERROR
```

Phase 1 试点工具：

```text
tools/line_tool.py
```

当前规则：

- line tool 启动时创建 `SUStateMachine`。
- 数字输入时进入 `TYPING` 状态。
- `TYPING` 状态下鼠标移动不再刷新吸附，避免输入状态与吸附状态冲突。
- 线段提交时进入 `CONFIRMING` 状态。
- ESC / 右键取消时进入 `CANCELLED` 状态。

## Transaction 事务安全层

新增文件：

```text
ops/transaction.py
```

核心类：

```text
SUTransaction
safe_execute
```

Phase 1 初步接入：

```text
tools/line_tool.py
tools/rectangle_tool.py
```

暂不接入：

```text
tools/pushpull_tool.py
```

原因：Push/Pull 是高风险工具，涉及面法线、拓扑、Boolean、封口、Undo，建议等 Phase 1 验证稳定后再纳入 Phase 2。

## 运行测试

推荐命令：

```bash
blender -b -P su_modeling_mode/tests/run_tests.py
```

也可以在普通 Python 环境中运行部分纯模块测试：

```bash
python su_modeling_mode/tests/run_tests.py
```

当前测试文件：

```text
tests/test_numeric_input.py
tests/test_fsm.py
tests/test_transaction.py
```

## 验收标准

1. Blender 可以正常安装、启用、禁用插件。
2. 启用和禁用时 Console 无红色报错。
3. 可以创建或切换到 “SU Modeling” 工作区。
4. 现有主要工具不被破坏。
5. `core/fsm.py` 可以独立测试。
6. `ops/transaction.py` 可以独立测试。
7. `tests/run_tests.py` 可以执行基础测试。
8. 插件包中不包含 `__pycache__` 或 `.pyc`。

## 已知限制

1. Phase 1 没有全面重构所有工具为 FSM。
2. Phase 1 没有引入 BVH 空间索引。
3. Phase 1 没有改写 Push/Pull 工具。
4. Phase 1 没有实现完整 SketchUp 皮肤化界面。
5. Phase 1 的 `workspace/su_keymap.py` 只是 API 边界，暂不注册全局快捷键。

## Phase 2 建议

1. `snap_engine.py` 引入 BVH 空间索引。
2. `pushpull_tool.py` 全面 FSM 化。
3. `topology_split.py` 增加自动化测试。
4. 所有工具逐步接入 `SUTransaction`。
5. 深化 SU 工作区 UI。
6. 增加左侧工具栏图标。
7. 完善 `preferences.py`，加入 Debug Tools 开关。
