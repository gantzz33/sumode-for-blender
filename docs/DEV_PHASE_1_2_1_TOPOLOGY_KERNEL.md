# Phase 1.2.1：Push/Pull Topology Kernel 推进说明

## 目标

v1.2.1 的目标不是一次性解决所有推拉几何问题，而是把推拉工具从“意图分类”继续推进到“可替换几何内核”的阶段。

本阶段重点建立三层边界：

```text
pushpull_tool.py       只负责 Modal / HUD / 鼠标交互
pushpull_intent.py     只负责判断用户意图
pushpull_kernel.py     只负责选择执行计划与后端
mesh_ops / CSG backend 负责具体几何执行
```

## 新增文件

```text
core/pushpull_kernel.py
```

主要职责：

```text
1. 定义 PushPullTopologyInfo
2. 定义 PushPullExecutionPlan
3. 判断当前面属于：FREE_SINGLE_FACE / SHELL_FACE / COPLANAR_SUBFACE / INNER_LOOP / UNKNOWN
4. 根据 intent + topology_info 选择执行后端
5. 将 TOPOLOGY_KERNEL 与 CSG_BOOLEAN 后端隔离
6. 为后续真正重写 topology kernel 预留稳定入口
```

## 更新文件

```text
core/pushpull_ops.py
```

更新后，推拉执行流程变为：

```text
classify_pushpull_intent()
        ↓
analyze_face_topology()
        ↓
select_execution_plan()
        ↓
execute_plan()
```

## 当前策略

```text
1. 贯穿开洞：强制 TOPOLOGY_KERNEL，不回退 CSG
2. 单面外推：优先 TOPOLOGY_KERNEL，失败可回退 CSG
3. 共面子面推拉：优先 TOPOLOGY_KERNEL，失败可回退 CSG
4. 整体外壳面推拉：优先 TOPOLOGY_KERNEL，失败可回退 CSG
5. 未知拓扑：优先 CSG，失败可回退 TOPOLOGY_KERNEL
```

## 自动化测试

新增：

```text
tests/test_pushpull_kernel.py
```

覆盖内容：

```text
1. NOOP intent 不执行
2. 贯穿开洞必须走 topology
3. 单面外推优先走 topology
4. 未知拓扑外推走 CSG
5. 实体外壳内推优先走 topology
```

## 下一步：v1.2.2

下一阶段建议开始实现真正的专用几何执行路径：

```text
1. pushpull_face_move.py：整面移动，不制造多余斜面
2. pushpull_subface_extrude.py：共面子面外推
3. pushpull_through_hole.py：贯穿开洞
4. pushpull_ring_hole.py：矩形 / 圆 / 多边形内环开洞
5. topology regression tests：自动构建 cube / subdivided face / offset ring 测试场景
```
