# Netlab（Mininet / SRv6 / QoS）

本目录放 Mininet 拓扑、FRR/tc/SRv6 配置模板和 supervisor 脚本。
目录名叫 `netlab` 而不是 `mininet`，避免与 Python 的 `import mininet` 冲突。

## 安全

- **只在专用 VM 内运行**；不要在本机宿主机执行会改路由/网卡的命令；
- Mininet、FRR、`tc`、`ip -6 route ... seg6` 需要 root；
- 清理命令（`mn -c`、`ip netns del`、`tc qdisc del`）先确认目标环境；
- 脚本使用参数列表调用外部命令，禁止 `shell=True`。

## 目录

```text
topologies/   lab_basic.json（唯一元数据）+ lab_basic.py（IPMininet 翻译）
supervisor/   lab 生命周期、1 Hz 采集、JSON Lines socket server
scripts/      run_topology.py、stop_topology.py、mock_supervisor.py、verify_p1.py
configs/      FRR / tc / SRv6 模板；从 ROSE tutorial 借鉴时要注明来源
```

P2 的平台入口（4 路由器 + 2 主机、OSPFv3、3 个 HTB class、
primary/backup 两条 SRv6 policy、3 条 DSCP 演示流）：

```bash
# root：启动实验 + 1 Hz 采集
sudo env PATH=/usr/lib/frr:$PATH \
  backend/.venv/bin/python netlab/scripts/run_topology.py

# 普通用户：停止并清理（supervisor 自己 net.stop）
backend/.venv/bin/python netlab/scripts/stop_topology.py

# 无 root：合成数据，供前端开发
backend/.venv/bin/python netlab/scripts/mock_supervisor.py
```

一次性自检（不常驻）：

```bash
# P1：OSPFv3 + SRv6 + 单个 voice HTB
sudo env PATH=/usr/lib/frr:$PATH \
  backend/.venv/bin/python netlab/scripts/verify_p1.py

# P2：三个 DSCP class + live apply + r3 备路径
sudo env PATH=/usr/lib/frr:$PATH \
  backend/.venv/bin/python netlab/scripts/verify_p2.py
```

预期 P1 以 `RESULT: srv6=PASS qos=PASS data=PASS` 结束，P2 以
`RESULT: classes=PASS primary=PASS backup=PASS restore=PASS` 结束。
运行前先停掉其他 lab（`stop_topology.py`）。前置条件（FRR daemon PATH、
`frr`/`frrvty` 组、`ospfd`/`ospf6d` AppArmor complain）见
`docs/DEVELOPMENT.md` §3.1。

## 拓扑阶段

- P1（已在 VM 验证）：4 路由器 + 2 主机，1 条 SRv6 policy，1 个 HTB class；
- P2（代码完成，待 VM 复验）：3 个 QoS class、2 条 policy（primary/backup）、
  r3 SID、DSCP 分类、运行中 `apply`；
- P3：拥塞 → SLA 越界 → 自动重路由 + 历史回放。

## 关键配置

- `seg6_enabled` 由 IPMininet 在每个节点 netns 内开启；不要改宿主机全局；
- FRR：用 OSPFv3 发布 locator；需要 IS-IS 时参考 `references/rose-srv6-tutorial/`；
- SRv6：IPMininet `enable_srv6`、`SRv6Encap`、`LocalSIDTable`、`End/End.X/End.T/End.DT6`；
- QoS：HTB leaf class + iperf3 `--dscp` + `tc flower ip_tos <dscp<<2>/0xfc`
  （P2）；`tc -j -s class` 是每 class 遥测来源；
- 运行中修改 class/policy：backend 调 supervisor `apply`，supervisor 用
  `netlab/supervisor/config.py` 重新校验并固定参数；失败回滚旧配置；
- 带宽整形与 netem 时延不要放同一接口（见 IPMininet `docs/tc.rst`）。

## 脚本约定

- 统一用 `backend/.venv/bin/python`（Python 3.12）；
- 启动时输出实验 ID、节点/链路/SID 清单；
- 停止时清理 namespace、FRR 进程、临时文件；
- 任何清理操作先打印目标，再执行。
