# DEV PHASE 1.3.1 - SU Move Copy / Guide / Flip

## 本次新增

### 1. Move Tool 增强

- Ctrl 改为 SketchUp 风格的单击切换复制模式，而不是按住生效。
- 复制模式开启后，HUD 显示 `+`，并尝试切换 modal cursor。
- 复制模式预览阶段原对象保持不动，视图中绘制目标副本包围盒。
- 支持移动/复制过程中输入距离。
- 第一次复制确认后，Move 工具保持激活，可继续输入：
  - `*n` / `xn`：按相同 delta 再复制 n 份。
  - `/n`：在原对象和第一次副本之间等分为 n 份；保留终点副本，只新增中间副本。

### 2. Guide Tool 参考线

- 新增 `su_mode.guide_tool`。
- 点击参考点，再点击方向点创建 SU 参考线。
- 支持输入距离和 X/Y/Z 锁轴。
- 参考线存储在 `_SU_Guides` collection，默认不渲染。
- 参考线进入 `snap_engine`，支持参考线端点和参考线最近点吸附。
- 新增显示/隐藏参考线、清除所有参考线操作。

### 3. Flip Tool 镜像/翻转

- 新增 `su_mode.flip_tool`。
- 做成 SU Flip 风格的一次性操作，不暴露 Blender Mirror Modifier。
- 支持红/绿/蓝轴方向选择，鼠标 hover 高亮。
- 支持 X/Y/Z 或方向键锁定轴。
- Ctrl 单击切换复制翻转，Alt 切换世界/本地坐标轴。

## 设计原则

本阶段功能优先满足 SU 操作心智：点工具、选参考、鼠标预览、输入数字、确认。Blender 原生能力只作为底层实现，不把 Modifier/Array/Mirror 属性面板作为主要交互。

## 已知边界

- Move Copy v1 主要面向 Object Mode 选中对象；编辑模式点/线/面复制仍需下一阶段专项处理。
- Guide Tool v1 已支持自由参考线和吸附；从边偏移参考线/参考点等 Tape Measure 完整能力待后续增强。
- Flip Tool v1 使用对象 transform 反射矩阵；对于需要彻底应用负缩放到 mesh data 的生产管线，可后续增加 Apply Geometry Flip 选项。
