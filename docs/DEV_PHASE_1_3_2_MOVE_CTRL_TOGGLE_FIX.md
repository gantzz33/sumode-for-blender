# DEV_PHASE_1_3_2_MOVE_CTRL_TOGGLE_FIX

## 目标

修正 SU Move 工具复制模式的 Ctrl 激活逻辑，使其更接近 SketchUp：

- 激活 Move 工具后，按一下 Ctrl 开启复制移动模式。
- 再按一下 Ctrl 关闭复制移动模式。
- Ctrl 是切换开关，不是按住生效。
- 开启复制模式时，HUD 和鼠标附近同时显示 `+` 反馈。
- 第一次复制完成后，继续支持 `*n` 和 `/n` 两类 SU 阵列输入。

## 主要修复

### 1. Ctrl 上升沿检测

上一版主要依赖 `LEFT_CTRL` / `RIGHT_CTRL` 按键事件。Blender modal operator 在不同平台和输入上下文下，可能不会稳定派发这些 raw modifier key events。

本版改为：

- 优先处理 raw Ctrl press/release。
- 同时监听任意事件上的 `event.ctrl` 状态。
- 只在 Ctrl 从未按下变为按下的“上升沿”切换一次。
- Ctrl 持续按住期间不会重复切换。
- Ctrl 松开后解除 latch，下一次 Ctrl 再按下才再次切换。

### 2. 鼠标和 HUD 双反馈

复制模式开启后：

- 尝试把 Blender modal cursor 切到 `CROSSHAIR`。
- HUD 显示 `+ 复制模式`。
- 鼠标附近绘制一个 `+`。

由于 Blender Python API 不提供完整自定义系统光标，这里采用“系统光标可用范围内变化 + 鼠标旁 overlay + HUD”的组合方案。

### 3. 阵列输入保持两类核心逻辑

第一次复制移动确认后：

- `*n`：按首次复制的 delta 继续复制 n 份。
- `/n`：在原始对象和第一次复制对象之间做等分插入。

`xn` 仍保留为兼容别名，但产品层建议主要引导用户使用 `*n` 和 `/n`。

## 验证

已通过：

```bash
python -m compileall -q su_modeling_mode
python su_modeling_mode/tests/run_tests.py
```

结果：42 个既有测试全部通过。
