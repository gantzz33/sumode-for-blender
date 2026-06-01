# DEV PHASE 1.3.6 - Move Auto Exit / Array-only Post Copy

## 背景

用户反馈：Move 工具在完成一次移动后仍保持激活，下一次鼠标点击容易误触发新的移动。

## 调整

- 普通 Move 确认提交后，立即结束 modal 工具，清理 HUD / 光标 / 状态栏。
- Copy Move 确认提交后，不再允许鼠标重新选择移动基点。
- 为保持 SketchUp 风格阵列输入，Copy Move 后进入一个很窄的“阵列等待模式”：
  - 只接收 `*n` / `xn` / `/n` 输入。
  - 鼠标点击、Enter 或 Esc 会退出 Move 工具。
  - 阵列提交完成后自动退出 Move 工具。
- 调试日志新增 `awaiting_array_only` 状态，方便确认是否处于阵列等待模式。

## 影响文件

- `tools/move_tool.py`
- `__init__.py`
- `blender_manifest.toml`

## 测试重点

1. 普通移动：选择对象 → Move → 点基点 → 点目标点，完成后 Move 工具应退出。
2. 普通移动完成后再次点击视图，不应继续移动对象。
3. 复制移动：Ctrl 开启复制 → 完成复制后可立即输入 `*5` 或 `/5`。
4. 复制移动完成后不输入阵列而点击视图，应退出工具，不应开始新移动。
5. 阵列输入完成后工具应退出。
