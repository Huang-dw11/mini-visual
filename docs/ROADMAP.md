# 阶段计划（大创）

> 目标：在 1 个学年内做出“可演示、可复现、可写报告”的 SRv6 QoS 可视化平台。
> 每个阶段以**能演示的闭环**为验收，不以代码量衡量。

## P0：环境与骨架（第 1 周）

**交付**

- 项目目录、文档（本仓库当前状态）
- 参考项目拉取到 `references/`（含 mimi-net/mininet）
- VM 环境：Ubuntu 26.04（或 24.04）、uv Python 3.12、
  本机 Mininet `/home/hdw/mininet` 2.3.1b4、FRR 10.5.1（apt）或 10.7.1、
  IPMininet v1.3.1（`references/ipmininet` 本地安装）
- 跑通 IPMininet `examples/srv6.py` 与 `tc_network.py`
- 确认内核 `seg6`、`tc`、FRR 可用；`seg6_enabled` 只在 VM 内开启

**验收**

- `./scripts/check-env.sh` 无 critical 失败
- `check_srv6_compatibility()` 返回 True
- 最小 SRv6 拓扑能 ping 通，`ip -6 route get` 能看到 segment list
- `tc -s class show` 有输出
- 环境步骤能按 `DEVELOPMENT.md` 复现

**风险**

- FRR 10.5.1 与 IPMininet 官方 10.7.1 的兼容性；如失败再源码编译；
- GitHub 下载不稳定：用 `references/` 本地源码或 `import-reference.sh` 导入 ZIP；
- Python 3.14 与 3.12 混用；venv 里必须单独装 Mininet；
- 宿主机网络被 Mininet 污染。**必须在 VM 内做。**

> **2026-11-24 验证记录**：FRR 10.5.1（apt）+ IPMininet v1.3.1 可跑官方
> `ipv6_segment_routing` 示例；`netlab/scripts/verify_p1.py` 输出
> `RESULT: srv6=PASS qos=PASS data=PASS`。Ubuntu 26.04 的 FRR AppArmor
> profile 会拦截 `/tmp` 配置，实验 VM 内需 `aa-complain ospfd ospf6d`
> （可恢复），并确保 daemon 在 `PATH`、root 在 `frr`/`frrvty` 组；
> 详见 `docs/DEVELOPMENT.md` §3.1。官方 `tc_network` 示例的 IPv4 OSPF
> 在 10.5.1 下仍有 nexthop 异常，QoS 以 `verify_p1.py` 的 OSPFv3 拓扑为准。

## P1：垂直切片（第 2–3 周）

**范围**

- 4 个路由器 + 2 个主机 + 1 个数据中心（或 8 节点简化版）
- 1 条 SRv6 policy（2–3 个 SID）
- 1 个 QoS class（先做 voice，EF/DSCP 46）
- 1 个 HTB class + 1 个 DSCP 分类规则
- supervisor 启动/停止/清理
- 1 Hz 采集：链路速率 + `tc -s class`
- FastAPI：`/health`、`/topology`、`/experiments/{id}/start|stop`、`/telemetry/snapshot`
- WebSocket 推送快照
- 前端：拓扑 + 链路利用率 + 一条曲线的实时更新

**验收**

- 一键启动拓扑，页面能看到拓扑和实时链路速率；
- 能选中一条 policy，看到 segment list；
- 停止实验后无 namespace/FRR 残留；
- 采集失败时页面有降级提示，不崩。

> **2026-11-26 P1 实现记录**：真实 VM 内已验证完整闭环。
> `run_topology.py` 启动 4 路由器 + 2 主机，OSPFv3 收敛约 12 s；
> r1 `ip -6 route get` 显示 `encap seg6 segs 2 [ fd00:2::100 fd00:4::100 ]`；
> voice class 约 8.5 Mbps，h1-r1 利用率约 85%，`tc` overlimits 持续增长；
> FastAPI 的 start/stop、snapshot、events、WS 均可用；`stop` 后
> iperf3 / Mininet shell / socket 均清理干净。前端 build + type-check 通过，
> mock supervisor 可在无 root 时复现同样 UI。剩余项：DSCP 字段分类、
> 历史持久化、客户端插值（P2/P3）。

## P2：策略与 QoS 可视化（第 4–6 周）

**范围**

- QoS class CRUD：voice / streaming / bulk，DSCP、优先级、带宽份额、队列参数
- SRv6 policy CRUD：src/dst、segment list、encap/inline、按 class 绑定
- 路径视图：desired vs observed、SID 标签、逐段指标
- 链路表：容量、时延、利用率、每 class 吞吐/丢包/队列
- 事件：policy changed、link up/down、collector error
- 前端：Paths、QoS 页面；拓扑 overlay 切换（health/cost/path）

**验收**

- 从页面创建/修改一条 policy，supervisor 能应用并回读；
- 三条 class 的流量能在同一拓扑上区分颜色；
- 修改 class 带宽后，`tc -s` 和页面曲线同步变化；
- 非法输入（不存在的节点/SID、越界带宽）被后端拒绝。

> **2026-12-01 P2 实现记录（代码完成，VM 复验待做）**：
> 完成 `qos_classes`/`srv6_policies` CRUD + `data/lab_state.json` 持久化 +
> revision/回滚；supervisor 新增 `apply` 命令，运行中重建 HTB + DSCP
> `tc flower ip_tos`，policy 用 `ip -6 route replace … encap seg6` 热更新，
> 失败回滚；新增 r3 SID `fd00:3::100` 与 `voice-backup` 备路径；
> 三条演示流用 iperf3 `--dscp` 打 EF/AF41/BE，合计 24 Mbps 进入 10 Mbps
> 接入链路；前端完成 QoS/Paths CRUD 表单、topology health/cost/path
> overlay、逐 class 曲线与链路表逐 class 指标。
> 已验证：`ruff` + 24 个后端测试、前端 type-check/build/vitest；
> 用 mock supervisor 在隔离 socket 上跑通 create/update/activate/delete、
> 启动同步、快照与 supervisor 回读。
> **待真实 VM 验证**：当前运行的 supervisor 是 P1 进程，需先 stop 再用 P2
> 代码重启，才能验证 DSCP 分类、live HTB apply、r3 备路径和 Activate 切换。
> 一键自检：`netlab/scripts/verify_p2.py`（`classes/primary/backup/restore`
> 四项 PASS），或在 Web 端按 QoS/Paths 页面操作后看 `tc -s` 与曲线。

## P3：流量动画、实验与回放（第 7–10 周）

**范围**

- 拓扑流动线/粒子：边宽/颜色 = 利用率，粒子 = 吞吐；
- 选中 policy 时沿 segment list 动画，Top-N 链路限制；
- 1 Hz 数据客户端插值，WebSocket 断线重连；
- 实验场景：正常 → 拥塞 → SLA 越界 → 重路由 → 恢复；
- 历史数据写入 SQLite，支持时间范围查询和回放；
- 事件时间线；
- 可选：iperf3 场景脚本、简单 SLA 规则。

**验收**

- 演示脚本能自动跑完“拥塞→越界→重路由→恢复”；
- 动画在 12 节点拓扑上流畅（浏览器 60fps 目标，至少 30fps）；
- 历史回放能重现同一段事件；
- 页面在 1 Hz 数据下无明显内存增长。

## P4：演示、报告与打包（第 11–12 周）

**范围**

- 一键启动/停止脚本；VM 快照/镜像；
- 演示用固定拓扑和场景；
- 截图、录屏、架构图、数据表；
- 报告/论文素材：设计决策、实验方法、结果对比；
- 代码清理、README 更新、许可证确认。

**验收**

- 新机器按文档 30–60 分钟能跑起来（不含 FRR 编译可预装镜像）；
- 演示 10 分钟内讲清“拓扑—QoS—SRv6 路径—遥测—可视化”；
- 报告能引用本项目的数据模型和实验结果。

## 演示场景（贯穿 P1–P3）

```text
拓扑：4 路由器 + 2 主机 + 1 DC（或 8 路由器）
业务：voice (EF) / streaming (AF41) / bulk (BE)
路径：voice 主路径 R1→R2→R4，备路径 R1→R3→R4
       bulk  走 R1→R3→R4 大带宽路径

1. 正常：voice 走主路径，时延 12ms；bulk 走备路径。
2. 注入：在主路径 R2 上打流/加 netem，链路利用率上升。
3. 越界：voice 时延 > 20ms 或丢包 > 1%，页面告警。
4. 重路由：切换 voice policy 到备路径，事件记录。
5. 恢复：voice 时延回落，bulk 受影响但仍在 SLA 内。
6. 展示：拓扑动画、SID 列表、每 class 曲线、事件时间线。
```

## 风险与缓解

| 风险 | 影响 | 缓解 |
|---|---|---|
| IPMininet/FRR 环境难装 | P0 拖延 | 先用官方示例验证；准备 VM 镜像/快照；必要时降级到 cnp3 v1.1 + Python 3.9（不推荐） |
| 无原生 IS-IS | 路由方案受限 | P1 用 OSPFv3；需要 IS-IS 时借鉴 ROSE FRR 配置 |
| HTB + IPv6 DSCP 分类复杂 | QoS 不生效 | 先用 `ip6tables` 打 mark + `tc fw`；P1 固化最小命令 |
| 前端动画性能 | 演示卡顿 | 只动画 Top-N；ECharts-only；降低刷新率 |
| 范围膨胀 | 做不完 | 严格按 P1/P2 验收；PCE/SRv6-PM/认证都不做 |
| 许可证 | 分发风险 | 不复制 GPL 代码；参考项目只读；最终许可证确认 |

## 里程碑

- [ ] M0：环境 + 文档 + 参考项目（P0）
- [ ] M1：一条 policy + 一个 class + 实时拓扑（P1）
- [ ] M2：三 class + 多 policy + 路径/SID 视图（P2）
- [ ] M3：拥塞→越界→重路由演示 + 回放（P3）
- [ ] M4：报告/演示/打包（P4）
