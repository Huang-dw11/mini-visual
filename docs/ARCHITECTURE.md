# 架构设计

> 目标：在 Mininet/IPMininet 的 SRv6 实验网络上，配置 QoS 与 SRv6 路径，
> 采集可解释的遥测数据，并在 Web 端展示“拓扑—路径—队列—SLA”的因果关系。

## 1. 约束与非目标

### 约束

- Mininet、FRR、`tc`、`ip -6 route ... seg6` 需要 root；Web 后端不应以 root 直接暴露。
- 运行环境是 Linux VM（Ubuntu 24.04/26.04），内核需要 SRv6（`seg6`）支持。
- IPMininet v1.3.1 要求 Python 3.12+、FRR >= 9（官方 installer 固定 10.7.1）；
  本项目固定 Python 3.12，优先用 apt FRR 10.5.1，必要时源码编译 10.7.1。
- 大创阶段以“可演示、可复现”为优先，不做生产级高可用。

### 非目标

- 完整 PCE/PCEP/BGP-LS、SRv6-PM eBPF、实时流分类硬件卸载。
- 多租户、认证、计费、审计。
- 持续逐包捕获与全量包级动画。
- 微服务/Kubernetes/NATS/Kafka。

## 2. 系统上下文

```text
┌──────────────────────────────────────────────────────────────┐
│ Browser                                                      │
│ Vue 3 + Vite + TS                                            │
│  ├─ ECharts：拓扑、流动线、时序图                            │
│  ├─ 可选 AntV X6：拓扑/路径编辑                              │
│  └─ Pinia：实验、遥测、选择状态                               │
└───────────────────────┬──────────────────────────────────────┘
                        │ REST /api/v1  +  WS /ws/telemetry
┌───────────────────────▼──────────────────────────────────────┐
│ FastAPI backend（非 root）                                   │
│  ├─ api/          路由：experiments、topology、srv6、qos      │
│  ├─ services/     业务编排、校验、策略模型                    │
│  ├─ telemetry/    快照聚合、历史、事件                        │
│  ├─ agents/       supervisor 客户端 / 协议                    │
│  └─ ws/           WebSocket hub（按 experiment 广播）          │
│                                                              │
│  SQLite：experiments、policies、classes、history、events      │
└───────────────────────┬──────────────────────────────────────┘
                        │ UNIX socket（推荐）/ 127.0.0.1 HTTP
┌───────────────────────▼──────────────────────────────────────┐
│ Mininet supervisor（root，独立进程）                          │
│  ├─ IPNet / IPTopo 生命周期                                   │
│  ├─ FRR、Linux seg6、tc/HTB/netem                             │
│  ├─ 采集：tc -s、接口计数、iperf3、tcpdump（按需）            │
│  └─ node agent：每个 netns 内的受限命令执行器                 │
└──────────────────────────────────────────────────────────────┘
```

### 2.1 为什么拆 supervisor

- **权限**：Mininet 和 tc 必须 root；FastAPI 作为普通用户运行，减少暴露面。
- **生命周期**：Mininet 是长生命周期进程，涉及信号、namespace、FRR 子进程清理；
  放在独立进程里更容易做 start/stop/cleanup。
- **可替换**：以后换成 Containerlab/真实设备时，backend 的 API 不变，只替换 supervisor。

### 2.2 P1 的简化

P1 不要求每个 namespace 跑常驻 agent。supervisor 可以直接用
`node.cmd()` / `node.popen()` 执行受限命令，并把结果聚合后通过 socket 返回。
P2 再把“每节点采集”抽成 `NodeAgent` 类，仍然由 supervisor 托管，不引入额外守护进程。

## 3. 数据模型

> 以后端 Pydantic 模型为准；前端 `src/types/` 保持同构。
> 所有 ID 使用短字符串；所有时间使用 Unix 毫秒或 ISO 8601（二选一，全局统一）。

### 3.1 拓扑

```python
class Node(BaseModel):
    id: str                      # r1, h1, dc1
    kind: Literal["router", "host", "dc"]
    mgmt_ip: IPv6Address | None = None
    sids: list[IPv6Address] = [] # locator / End / End.X 等
    role: str | None = None      # 可选：pe/ce/dc
    x: float | None = None       # 前端布局提示（非物理坐标）
    y: float | None = None

class Link(BaseModel):
    id: str                      # r1-r2
    src: str
    dst: str
    capacity_mbps: float
    delay_ms: float = 0
    jitter_ms: float = 0
    loss_pct: float = 0
    # 可扩展：parallel links、SRLG、cost

class Topology(BaseModel):
    id: str
    name: str
    nodes: list[Node]
    links: list[Link]
```

### 3.2 QoS

```python
class QueueParams(BaseModel):
    kind: Literal["htb", "hfsc", "tbf"] = "htb"
    rate_mbps: float | None = None
    ceil_mbps: float | None = None
    burst: str | None = None
    priority: int = 0
    quantum: int | None = None

class QoSClass(BaseModel):
    id: str                      # voice / streaming / bulk
    name: str
    dscp: list[int]              # 例如 voice=46(EF), streaming=34(AF41), bulk=0
    priority: int                # 越大越优先
    bandwidth_share: float       # 0..1，相对链路容量
    queue: QueueParams
    color: str                   # 前端图例颜色
    tc_classid: str | None = None  # 运行期 HTB classid，如 5:10（P1 仅 voice）
```

### 3.3 SRv6 策略

```python
class SRv6Policy(BaseModel):
    id: str
    name: str
    src: str                     # 源节点/主机 ID
    dst: str                     # 目的节点/主机 ID
    class_id: str                # 绑定 QoS class
    segment_list: list[IPv6Address]
    mode: Literal["encap", "inline"] = "encap"
    active: bool = True
    # 可扩展：BSID、候选路径、权重、hold-down
```

### 3.4 遥测

```python
class LinkStats(BaseModel):
    link_id: str
    rx_mbps: float
    tx_mbps: float
    utilization: float           # 0..1，取 rx/tx 较大值 / capacity
    errors: int = 0

class ClassStats(BaseModel):
    link_id: str
    class_id: str
    tx_mbps: float
    packets: int
    drops: int
    overlimits: int
    backlog_bytes: int

class PathStats(BaseModel):
    policy_id: str
    latency_ms: float | None
    jitter_ms: float | None
    loss_pct: float | None
    observed_segments: list[IPv6Address] | None
    status: Literal["ok", "degraded", "down", "unknown"]

class Event(BaseModel):
    id: str
    ts: int
    type: Literal[
        "link_down", "link_up", "congestion", "sla_violation",
        "policy_changed", "experiment_started", "experiment_stopped",
        "collector_error",
    ]
    severity: Literal["info", "warning", "critical"]
    entity: str                  # link id / policy id / node id
    message: str

class TelemetrySnapshot(BaseModel):
    experiment_id: str
    ts: int
    links: list[LinkStats]
    classes: list[ClassStats]
    paths: list[PathStats]
    events: list[Event]
```

### 3.5 P1 固定拓扑（lab-basic）

拓扑与 QoS/SRv6 参数的唯一来源是 `netlab/topologies/lab_basic.json`；
`lab_basic.py` 只负责把它翻译成 IPMininet 对象，backend 直接读取 JSON
提供 `/topology`，supervisor 也读同一份，避免两处漂移。

```text
h1 -- r1 -- r2 -- r4 -- h2
       \    /
        r3
```

- 4 路由器 + 2 主机；`h1-r1` 为 10 Mbps 接入链路，其余 100 Mbps；
- OSPFv3 提供 underlay 可达性；
- SRv6 policy `voice-primary`：`h1 → [fd00:2::100 (r2, End.X), fd00:4::100 (r4, End.DX6)] → h2`；
- QoS class `voice`：DSCP 46（EF），HTB `5:10`，rate 5 Mbps / ceil 10 Mbps；
- P1 用 **UDP dst_port 5004** 作为 voice 分类标记（`tc flower`），
  DSCP 字段匹配留到 P2；
- 演示流量：h1→h2 iperf3 UDP 8 Mbps，端口 5004，包长 1000；
- 链路顺序固定为 `r4-h2, r2-r4, r1-r2, h1-r1, r1-r3, r3-r4`，因为
  IPMininet 的 SRv6 helper 使用节点的第一个接口作为出接口。

## 4. API 与 WebSocket

### 4.1 REST

统一前缀 `/api/v1`，返回 JSON；错误格式：

```json
{"error": {"code": "POLICY_NOT_FOUND", "message": "..."}}
```

| 方法 | 路径 | 作用 |
|---|---|---|
| GET | `/health` | 健康检查 |
| GET | `/topology` | 当前拓扑（节点、链路、SID） |
| POST | `/experiments` | 创建实验（拓扑 + classes + policies） |
| GET | `/experiments` | 实验列表 |
| GET | `/experiments/{id}` | 实验详情/状态 |
| POST | `/experiments/{id}/start` | 启动 Mininet 与采集 |
| POST | `/experiments/{id}/stop` | 停止并清理 |
| GET | `/qos/classes` | 列出 QoS class |
| POST/PUT/DELETE | `/qos/classes/{id}` | 管理 class |
| GET | `/srv6/policies` | 列出 SRv6 policy |
| POST/PUT/DELETE | `/srv6/policies/{id}` | 管理 policy |
| POST | `/srv6/policies/{id}/activate` | 切换路径（记录事件） |
| GET | `/telemetry/snapshot?experiment_id=` | 最新快照 |
| GET | `/telemetry/history?experiment_id=&from=&to=` | 历史（降采样） |
| GET | `/events?experiment_id=` | 事件列表 |

### 4.2 WebSocket

`WS /ws/telemetry?experiment_id=<id>`

服务端 1 Hz 推送；客户端断线重连并拉取 `/telemetry/snapshot` 补齐。

连接建立后先发一条状态消息，再开始推送遥测：

```json
{"type": "status", "supervisor": {"available": true, "running": true,
 "experiment_id": "exp-lab-basic", "uptime_s": 12.4, "error": null,
 "traffic": true}}
```

**为什么不用 SSE**：当前快照和事件可以共用一个连接，未来还要客户端→服务端
（订阅/暂停/切换 experiment）的控制消息；FastAPI 原生支持 WS。SSE 的优点是
浏览器自动重连和 `Last-Event-ID`，但只适合单向推送。决策见 ADR-008。

```json
{
  "type": "telemetry",
  "experiment_id": "exp-001",
  "ts": 1760000000000,
  "links": [
    {"link_id": "r1-r2", "rx_mbps": 42.3, "tx_mbps": 38.1,
     "utilization": 0.42, "errors": 0}
  ],
  "classes": [
    {"link_id": "r1-r2", "class_id": "voice", "tx_mbps": 2.1,
     "packets": 1720, "drops": 0, "overlimits": 0, "backlog_bytes": 0}
  ],
  "paths": [
    {"policy_id": "voice-primary",
     "latency_ms": 12.4, "jitter_ms": 1.1, "loss_pct": 0.0,
     "observed_segments": ["fc00::1", "fc00::2"], "status": "ok"}
  ],
  "events": []
}
```

事件也可以走同一 WS：

```json
{"type": "event", "event": {"id": "ev-1", "ts": 1760000000000,
 "type": "sla_violation", "severity": "critical",
 "entity": "voice-primary", "message": "latency 38ms > 20ms"}}
```

### 4.3 Supervisor IPC（P1）

backend 不以 root 运行；supervisor 以 root 启动，通过 **UNIX socket JSON Lines**
接受受限指令。默认 `data/supervisor.sock`，可用 `MINIVISUAL_SOCKET` 覆盖。

请求：`{"id": "<uuid>", "cmd": "<command>", "params": {...}}\n`

| cmd | 作用 |
|---|---|
| `status` | `{running, experiment_id, uptime_s, error}` |
| `topology` | 固定拓扑元数据（节点/链路/QoS class/SRv6 policy） |
| `start` | 构建 IPNet、配置 HTB/SRv6、等待 OSPFv3、启动演示流量与 1 Hz 采集 |
| `stop` | 停止流量/采集并 `net.stop()`，清理 namespace 与 FRR |
| `snapshot` | 最近一次 `TelemetrySnapshot`（无则 `null`） |
| `shutdown` | 停止实验并退出 supervisor |

响应：`{"id": "...", "ok": true, "result": {...}}` 或
`{"id": "...", "ok": false, "error": {"code": "...", "message": "..."}}`。

约束：

- socket 属主设为 `SUDO_UID`，权限 `0660`，只允许本机普通用户 backend 连接；
- supervisor 只接受上表命令，参数只包含 experiment/topology id，
  **不接受任意设备名或 shell 字符串**；
- `start` 最长等待 OSPFv3 收敛 60 s；失败时 `net.stop()` 后返回错误；
- 采集失败不中断 supervisor：写入 `collector_error` 事件，快照保留其他字段。

P1 在没有 root/supervisor 时，backend 仍可提供 `/topology`（读取
`netlab/topologies/lab_basic.json`）和健康状态；遥测端点返回 `503`，
前端显示“supervisor 未运行”的降级提示。`netlab/scripts/mock_supervisor.py`
可在无 root 环境下产生合成快照，用于前端开发。

## 5. 遥测管线

### 5.1 数据源

| 指标 | 来源 | 频率 |
|---|---|---|
| 链路 rx/tx 字节 | `/sys/class/net/<if>/statistics/{rx,tx}_bytes` | 1 Hz |
| 链路错误/丢弃 | `/sys/class/net/<if>/statistics/{rx,tx}_{errors,dropped}` | 1 Hz |
| 每 class 字节/包/丢包/队列 | `tc -s class show dev <if>` | 1 Hz |
| qdisc 队列/丢包 | `tc -s qdisc show dev <if>` | 1 Hz |
| 每流吞吐/时延/抖动/丢包 | `iperf3 --json`、`ping`/`mtr` | 按实验 |
| SRv6 路径 | `ip -6 route get <dst>`、`tcpdump -v`（采样） | 按需 |

### 5.2 速率换算

```text
rx_mbps = (rx_bytes_now - rx_bytes_prev) * 8 / Δt_seconds / 1_000_000
```

- 首次采样只记录基线，不产生速率；
- `now < prev` 视为计数器重置，跳过该周期；
- 所有链路/class 指标保留 2 位小数；
- 1 分钟聚合写入 SQLite，原始 1 Hz 快照保留在内存环形缓冲（默认 5 分钟）。

P1 实现：supervisor 的 `snapshot.events` 只包含 **自上一快照以来的新事件**
（避免每秒重复）；backend 把它们聚合到内存事件环，`/events` 与 WS 都从
这个环读取。实验生命周期事件由 backend 记录，supervisor 的同名事件被忽略。

### 5.3 采集实现

- P1：supervisor 内一个 `asyncio` 任务，每 1 s 遍历节点，调用受限命令；
- 每个 netns 用 `node.popen([...])`，不要 `shell=True`；
- 解析 `tc -s class` 时按 `classid` 映射到 `QoSClass`；
- 采集失败不阻塞主循环，生成 `collector_error` 事件并降级；
- 前端只接收聚合快照，不直接调用 Mininet。

## 6. SRv6 + QoS 工作流

```text
1. 前端创建 Experiment：topology + classes + policies
2. backend 校验并持久化
3. supervisor 构建 IPNet：
   - 节点/链路/地址
   - sysctl net.ipv6.conf.all.seg6_enabled=1
   - FRR（OSPFv3 或 ROSE 的 IS-IS 配置）
   - tc qdisc/class/filter（HTB + DSCP 分类）
4. supervisor 安装 SRv6 路由：
   - ip -6 route add <dst>/128 encap seg6 mode encap segs <SID list> dev <if>
   - 或在源节点使用 inline 模式
5. 打流 + 采集（iperf3、tc -s、接口计数）
6. backend 聚合 → WS → 前端动画/图表
7. SLA 越界/人工触发 → 切换 policy → supervisor 更新路由 → 记录事件
```

### 6.1 QoS 实现要点

- 链路出口用 HTB 做层级整形：每 class 一个 leaf class；
- DSCP 分类可用 `tc flower`/`u32`，或 `ip6tables` 打 mark + `tc fw`；
  具体命令在 P1 用最小拓扑验证后固化到 `netlab/configs/`；
- `tc -s class show` 是每 class 吞吐/丢包的主要来源；
- 注意 IPMininet 文档的提醒：带宽整形和 netem 时延不要放在同一接口上，
  否则 HTB 计算会被 netem 队列干扰；需要时在中间加 switch 分离。

### 6.2 SRv6 实现要点

- `seg6_enabled` 要在所有转发接口上开启；
- IPMininet 提供 `enable_srv6`、`SRv6Encap`、`LocalSIDTable`、
  `SRv6EndFunction` / `End.X` / `End.T` / `End.DT6` / `End.B6` 等原语；
- IPMininet 没有完整 SRv6 policy/PCE：segment list 的选取由本项目简化实现
  （预定义候选路径 + 按 class 权重选择 + 阈值重路由）；
- 路径验证：`ip -6 route get`、`traceroute6`、`tcpdump -v` 看 SRH；
- 如果必须用 IS-IS：IPMininet 原生配置模块没有 isisd，需要借鉴 ROSE tutorial 的
  FRR 配置或自行扩展；否则先用 OSPFv3。

## 7. 前端设计

### 7.1 页面

| 页面 | 内容 |
|---|---|
| Overview | 实验状态、链路/路径健康、当前告警、关键 KPI |
| Topology | 拓扑主工作区：节点、链路、SID、流量动画、overlay 切换 |
| Paths | SRv6 policy 列表、segment list、desired vs observed、逐段指标 |
| QoS | class 表、DSCP、队列参数、每 class 吞吐/丢包/队列时序 |
| Experiments | 创建/启动/停止、场景、历史、回放 |
| Events | 时间线：拥塞、SLA、重路由、链路事件 |

### 7.2 拓扑与流量动画

推荐先用 **ECharts** 完成 90% 的效果：

- `graph` 画节点/边；
- `lines` + `effect` 画流动粒子/拖尾；
- 边宽/颜色 = 利用率，粒子速度/密度 = 吞吐；
- 选中 policy 时用 `polyline: true` 沿 segment list 动画；
- class 颜色统一由后端 `QoSClass.color` 下发。

```js
series: [{
  type: 'lines',
  coordinateSystem: 'cartesian2d',
  polyline: true,
  effect: {
    show: true,
    period: 3,              // 越小越快；可按速率映射
    trailLength: 0.2,
    symbol: 'circle',
    symbolSize: 5
  },
  lineStyle: { width: 1, curveness: 0.1, opacity: 0.35 },
  data: links.map(l => ({
    coords: [[l.x1, l.y1], [l.x2, l.y2]],
    lineStyle: { width: 1 + 5 * l.utilization }
  }))
}]
```

需要“拓扑编辑/端口/路径拖拽”时，再引入 **AntV X6**；不要让 X6 和 ECharts
同时负责同一块画布。建议：X6 负责拓扑/路径编辑，ECharts 负责图表。

### 7.3 数据流与性能

- WebSocket 1 Hz；前端用 `requestAnimationFrame` 在两次快照之间插值；
- 只对 Top-N 活跃链路做粒子动画，其余用静态边宽/颜色；
- 历史图表按 1 s/5 s/1 min 降采样；
- 拓扑节点数控制在 12 以内（P1），避免布局和动画开销；
- 不在前端保存全量历史，只保留窗口数据。

### 7.4 QoS 可视化编码规范

> QoS 不是“把流量变快”，而是**拥塞时**按优先级分配队列、带宽和丢包。
> 空闲链路上 voice 和 bulk 都能跑满；只有制造拥塞，优先级才可见。

分三层展示，不要把三层混成一个指标：

| 层 | 内容 | 数据源 |
|---|---|---|
| 配置层（期望） | class 表：DSCP、priority、rate/ceil、queue；HTB 树 | `QoSClass` 模型 |
| 链路层（实测） | 总利用率、每 class 吞吐、backlog、drops | 接口计数 + `tc -s class` |
| 端到端（体验） | 每 policy 的 latency/jitter/loss、SLA、重路由 | DSCP 探针（ping/iperf3） |

视觉编码统一如下：

| 语义 | 推荐编码 | 不要用 |
|---|---|---|
| 链路总利用率 | 边颜色（绿→黄→红）+ 线宽；全站只选一种宽度语义 | 同时用宽度表示吞吐和利用率 |
| 每 class 吞吐 | 边上按 class 堆叠的色带；颜色由后端 `QoSClass.color` 下发 | 只用一种颜色表示所有 class |
| priority | class 泳道顺序、堆叠顺序、HTB 树层级 | **粒子速度** |
| 队列积压 | 出口节点旁的 buffer/backlog 条 | 只写一个数字 |
| drops / overlimits | 红色角标或闪烁；按 class 区分 | 混进总丢包 |
| latency / jitter / loss | 曲线 + Paths 卡片；如需动画，选中 policy 时单独开一个延迟视图 | 和吞吐共用同一条粒子的速度语义 |
| 路径 | 选中 policy 时沿 segment list 高亮/动画 | 所有路径同时动画 |

实现约束：

- **粒子速度最多表达一种语义**：默认编码吞吐，且只对 Top-N 活跃链路；如果要改
  表达时延，只对选中的 policy 单独开视图并更新图例，禁止在同一视图里混用。
  ECharts `lines.effect.period` 是 series 级，每链路不同速度需拆 series。
- **per-class 时延不能只靠 `tc`**：`tc -s class` 给 bytes/packets/drops/
  overlimits/backlog；latency/jitter/loss 需要按 DSCP 打标后用 ping/iperf3
  测量。页面上要区分“配置值”和“实测值”。
- QoS 是**出口**语义：拓扑上要标明方向/出口节点，避免把入方向也算进去。
- 演示叙事：正常 → bulk 打流造成拥塞 → voice 仍低时延、bulk backlog/丢包上升 →
  voice 越 SLA → 重路由 → 恢复。没有拥塞，QoS 页面只能看到配置，看不到效果。

## 8. 安全与部署

### 8.1 权限边界

- supervisor 以 root 运行，只接受 backend 的受限指令；
- backend 以普通用户运行；默认绑定 `127.0.0.1`；
- 所有命令走 allowlist：`tc`、`ip`、`iperf3`、`ping`、`traceroute6`、`tcpdump`（按需）；
- 禁止任意 shell、禁止把用户输入拼进命令；
- 大创阶段不做认证，但只在 VM/本机使用，不暴露到公网。

### 8.2 开发/生产

- 开发：Vite `:5173` + FastAPI `:8000`，Vite 代理 `/api`、`/ws`；
- 演示：`npm run build`，FastAPI 托管 `frontend/dist`，同源，无 CORS；
- 运行：VM + `tmux`/systemd；提供一键启动和清理脚本；
- 数据：SQLite 放 `data/`，实验输出放 `data/experiments/<id>/`。

## 9. 决策记录（ADR）

| ID | 决策 | 理由 | 代价 |
|---|---|---|---|
| ADR-001 | 前端用 Vue 3 + Vite + TS | 仪表盘型 SPA；ECharts/X6 框架无关；小团队上手快 | 若团队更熟 React，需重估 |
| ADR-002 | 前后端分离 | 实时 WS、独立开发、生产同源托管 | 多一个构建步骤 |
| ADR-003 | 仿真用 IPMininet v1.3.1 | SRv6/tc/FRR 原语成熟，省底座工作量 | Python 3.12/FRR 10.5+ 环境较重；无原生 IS-IS |
| ADR-004 | 聚合遥测，不常驻抓包 | 可扩展、开销低、贴合 QoS 语义 | 没有逐包细节，需按需抓包补充 |
| ADR-005 | Maeto 只做设计参考 | QoS/PCE/UI 形态高度相关 | 不能直接复用代码 |
| ADR-006 | MiniNAM 不进架构 | 桌面/Tkinter/逐包，无法 Web 化 | 少一个现成动画工具 |
| ADR-007 | 大创阶段不做认证 | 降低复杂度，本地演示 | 不能公网暴露 |
| ADR-008 | 实时遥测用 WebSocket，不用 SSE | 快照 + event 可复用一条连接；未来需要客户端→服务端控制；FastAPI 原生 WS | 重连/心跳/补齐要自己写 |
| ADR-009 | QoS 用“配置层 + 链路层 + 端到端”三层编码，不用粒子速度表达优先级 | 优先级是队列/丢包/时延语义，不是速度；用速度会误导演示 | 需要更多图表/面板 |

## 10. 待验证问题

1. **已验证（2026-11-24）**：IPMininet v1.3.1 + Ubuntu 26.04 + Python 3.12 +
   apt FRR 10.5.1 可跑 OSPFv3 + SRv6 示例；前提是 daemon 在 `PATH`、
   root 在 `frr`/`frrvty` 组、`ospfd`/`ospf6d` 的 AppArmor 放行 `/tmp`
   （实验 VM 内 `aa-complain`）。详见 `docs/DEVELOPMENT.md#31-系统包与-frr`。
2. HTB + IPv6 分类：已验证 `tc flower ip_proto udp dst_port` 可用，
   `tc -s class` 能读到每 class bytes/drops/overlimits。**P1 用 UDP/5004
   作为 voice 标记**；DSCP 字段匹配（`flower`/`u32`/`fw`）留到 P2 固化。
3. **已验证**：OSPFv3 足够支撑 SRv6 locator 可达性；P1 的 `fd00:2::/64`、
   `fd00:4::/64` locator 通过 OSPFv3 可达，不需要 IS-IS。
4. **已验证**：`ip -6 route get` 可看到 encap SID list；`ip -6 rule list` +
   `ip -6 route show table 1` 可看到 LocalSIDTable/End.X/End.DX6；
   `ping6` 可验证端到端。`traceroute6`/tcpdump 作为补充。
5. SQLite 是否足够；如果历史数据量大，再考虑 InfluxDB/Prometheus。
6. 前端选 ECharts-only 还是 ECharts + X6；P1 先用 ECharts-only。
