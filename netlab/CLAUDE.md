# Mininet — Claude Code 安全规则

## 红线

- 只在专用 VM 内运行；不要改宿主机网络、路由、`/etc/hosts`。
- Mininet/FRR/tc/`ip -6 route ... seg6` 需要 root；执行前先打印目标环境。
- 不要运行 `sudo mn -c`、`ip netns del`、`tc qdisc del` 等清理命令，
  除非用户明确同意并确认是 VM。
- 所有命令用参数列表；禁止 `shell=True`；禁止把用户输入拼进命令。
- 停止脚本先列出要清理的 namespace/进程，再执行。

## 本机环境（2026-11-24 实测）

- Mininet 源码 `/home/hdw/mininet`（2.3.1b4），`mn` 在 `/usr/local/bin/mn`。
- 项目用 `backend/.venv/bin/python`（3.12）跑拓扑脚本。
- FRR **10.5.1 已安装**（apt）；daemon 在 `/usr/lib/frr`，不在默认 `PATH`，
  启动 IPMininet 时必须 `sudo env PATH=/usr/lib/frr:$PATH ...`。
- `root` 需要加入 `frr`/`frrvty` 组（IPMininet installer 也会做）：
  `sudo usermod -a -G frr,frrvty root`。
- Ubuntu 26.04 的 FRR AppArmor profile 会拦截 `/tmp/ospfd_*`、`/tmp/ospf6d_*`
  配置和 pid；实验 VM 内先 `sudo aa-complain /etc/apparmor.d/ospfd /etc/apparmor.d/ospf6d`，
  结束后 `sudo aa-enforce ...` 恢复。
- 宿主机 `seg6_enabled=0` 不影响实验：IPMininet 在每个节点 netns 内设置
  `seg6_enabled=1`；不要在宿主机全局开启。
- 验证脚本：`sudo env PATH=/usr/lib/frr:$PATH backend/.venv/bin/python netlab/scripts/verify_p1.py`。

## 约定

- 拓扑放 `topologies/`，配置模板放 `configs/`，脚本放 `scripts/`。
- P2（代码完成，待 VM 复验）：4 路由器 + 2 主机（先不做 DC），
  3 个 HTB class、2 条 SRv6 policy（primary/backup）、3 条 DSCP 演示流。
- FRR：用 OSPFv3；需要 IS-IS 时参考 `references/rose-srv6-tutorial/`。
- QoS：HTB leaf class + iperf3 `--dscp` + `tc flower ip_tos`；
  `tc -s class` 是每 class 遥测来源；带宽整形和 netem 时延不要放同一接口。
- SRv6：`enable_srv6`、`SRv6Encap`、`LocalSIDTable`、`End/End.X/End.T/End.DT6`。
- 运行中配置：backend 调 `apply`；`supervisor/config.py` 重新校验并只生成
  固定参数列表；失败回滚旧 classes/policies。
- 每次启动输出实验 ID、节点/链路/SID 清单；停止时清理干净。
