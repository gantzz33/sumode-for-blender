# SU Modeling Mode Phase 1.2：Push/Pull 专项重构推进说明

> 版本：v1.2.0 Push/Pull Refactor Foundation  
> 目标：停止对 `pushpull_tool.py` 做零散补丁，开始把推拉工具拆成可维护、可测试、可替换的语义执行架构。

---

## 1. 本阶段为什么要做

Phase 1 已完成工作区、单位设置、FSM、Transaction、测试骨架等基础设施。当前最大不稳定点集中在推拉工具：

```text
1. 侧面被画线切分后，连续外推 / 内推容易生成斜面或破面
2. 矩形偏移后贯穿挖洞，底面布线可能混乱
3. 圆 / 多边形 / 偏移内环推拉时，CSG 与拓扑路径边界不清晰
4. pushpull_tool.py 同时承担 UI、交互、判断、执行，后续继续叠 if/else 会失控
```

因此 Phase 1.2 的第一步不是强行一次修完所有几何问题，而是先建立“推拉语义路由层”。

---

## 2. 本版新增文件

```text
core/
├─ pushpull_intent.py
└─ pushpull_ops.py

tests/
└─ test_pushpull_intent.py

docs/
└─ DEV_PHASE_1_2_PUSHPULL_REFACTOR.md
```

---

## 3. 新增架构说明

### 3.1 `core/pushpull_intent.py`

职责：只判断“用户这次推拉到底想做什么”，不直接修改模型。

当前定义的语义模式：

```text
EXTRUDE_OUTWARD：正向外推 / 生成体积
CUT_INWARD：负向内推 / 非贯穿切入
THROUGH_HOLE：明确贯穿开洞
REFERENCE_ALIGN：参考面对齐，暂作为距离解析来源
NOOP：距离过小或无效操作
```

这样做的价值是：

```text
1. 推拉模式判断可以被单元测试覆盖
2. UI 交互代码不再直接决定调用哪个底层布尔 / 拓扑函数
3. 后续可以逐个替换具体模式的几何内核
```

---

### 3.2 `core/pushpull_ops.py`

职责：根据 `PushPullIntent` 调用当前阶段的后端实现。

当前临时路由：

```text
THROUGH_HOLE      → legacy topology push/pull
EXTRUDE_OUTWARD   → CSG push/pull
CUT_INWARD        → CSG push/pull
```

注意：这不是最终几何内核，只是把原来散落在工具里的选择逻辑集中到一个明确边界内。

---

### 3.3 `tools/pushpull_tool.py`

本版修改：

```text
1. 保留用户上传的 V14 Hybrid 交互逻辑
2. 保留参考面吸附、贯穿吸附、数字输入、Overlay 预览
3. 初步接入 FSM 状态：IDLE / HOVER / DRAGGING / TYPING / CONFIRMING
4. 执行阶段改为调用 core.pushpull_ops.execute_pushpull()
5. 不再在工具文件内直接选择 legacy / CSG
```

---

## 4. 测试覆盖

新增：

```text
tests/test_pushpull_intent.py
```

覆盖内容：

```text
1. 极小距离应为 NOOP
2. 正距离应为 EXTRUDE_OUTWARD
3. 负距离非贯穿应为 CUT_INWARD
4. 贯穿吸附应为 THROUGH_HOLE
5. 数字输入接近背面距离应为 THROUGH_HOLE
6. 参考吸附距离应先于语义分类生效
```

---

## 5. 当前仍然没有彻底解决的问题

本版是 Phase 1.2 的架构起点，不是最终推拉完成版。

仍需继续专项处理：

```text
1. 子面推拉应避免依赖 Boolean 作为默认路径
2. 侧面切分后的内推应识别为“子面凹入重建”而不是简单 CSG
3. 矩形内环贯穿挖洞应建立稳定的 outer ring + inner ring 四边环带重建
4. 圆 / 多边形偏移后推拉需要独立处理 n-gon 内环拓扑
5. 推拉后应尽量保留 SketchUp 式清晰边界线，而不是完全溶解共面线
```

---

## 6. 下一步建议

Phase 1.2 的下一轮建议命名为：

```text
v1.2.1 Push/Pull Topology Kernel
```

重点开发：

```text
1. core/pushpull_topology.py
2. 明确区分：整面移动、子面外推、子面内推、贯穿开洞
3. 对矩形内环开洞做专用拓扑重建
4. 对 n-gon 内环开洞做三角化 / 环带重建兜底
5. 增加 Blender 内部几何构造测试
```

---

## 7. 验收标准

当前 v1.2.0 的验收标准：

```text
1. 插件可以正常安装、启用、禁用
2. 原有工具入口不丢失
3. 推拉工具仍可交互使用
4. pushpull_intent.py 单元测试通过
5. pushpull_tool.py 不再直接分散选择 legacy / CSG
6. 后续开发者可以在 pushpull_ops.py 中替换每种语义模式的几何内核
```
