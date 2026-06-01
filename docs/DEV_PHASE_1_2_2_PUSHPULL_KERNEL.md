# DEV Phase 1.2.2 - Push/Pull Topology Kernel Boundary

## 本轮目标

把 Push/Pull 从“工具层直接决定执行细节”继续推进到“语义意图 -> 拓扑上下文 -> 执行计划 -> 后端执行”的结构，为后续真正实现 SketchUp 风格的子面推拉、贯穿开洞、共面切分面外推打基础。

## 新增目录

```text
core/pushpull/
├─ __init__.py
├─ validators.py      # 距离、容差、索引等通用校验
├─ loops.py           # 纯 2D 环/多边形工具，可脱离 Blender 测试
├─ face_context.py    # BMesh 面上下文抽取，输出可序列化 FaceContext
├─ classify.py        # FaceContext -> 拓扑类型
└─ execute.py         # 执行计划后端适配与 fallback 循环
```

## 已集成内容

- `core/pushpull_kernel.py` 现在委托 `core.pushpull.face_context` 做面上下文抽取。
- `core/pushpull_kernel.py` 继续保持旧的 `PushPullTopologyInfo` / `select_execution_plan` 接口，避免破坏现有工具层。
- `core/pushpull.execute.execute_semantic_plan()` 抽出了后端执行/fallback 循环，允许纯单元测试注入 fake executor。
- `core/mesh_ops.py` 的贯穿背面检测增加了安全条件：不仅检测源面中心是否落在背面内，也要求源面所有顶点投影后都落在背面内，避免边界附近误选背面导致破洞。
- 插件版本更新为 `1.2.2`。

## 当前测试

```text
Ran 32 tests
OK
```

新增测试文件：

```text
tests/test_pushpull_package.py
```

覆盖内容：

- 环方向、面积、质心
- 点在多边形内/边界判断
- 内环是否完全包含于外环
- loop 起点对齐
- 距离容差校验
- FaceContext 拓扑分类
- 语义执行计划 fallback

## 下一步建议

1. 在 Blender 内写可重复的场景测试脚本：创建 cube、切分面、偏移矩形、执行 Push/Pull，然后检查 face/edge 数量和开放边数量。
2. 把 `mesh_ops.py` 里的贯穿开洞、子面外推、壳面移动继续拆到 `core/pushpull/` 下的专门执行器文件。
3. 为 `FaceContext` 增加 coplanar island 收集能力，用于处理同一平面多个切分子面的 SU 式面域选择。
