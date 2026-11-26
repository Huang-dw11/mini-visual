# References（只读参考项目）

本目录存放**只读**的上游参考项目，不参与本项目构建，也**不要提交到本项目仓库**。
`.gitignore` 已忽略 `references/*`，仅保留本说明。

## 本地参考项目

| 目录 | 上游 | 许可证 | 用途 |
|---|---|---|---|
| `mininet/` | [mimi-net/mininet](https://github.com/mimi-net/mininet) | BSD-3-Clause | IPMininet v1.3.1 固定的 Mininet fork；装进 backend venv 的本地源码 |
| `ipmininet/` | [mimi-net/ipmininet](https://github.com/mimi-net/ipmininet) | GPL-2.0 | IPMininet v1.3.x API、SRv6/tc 实现、补丁参考；运行时通过依赖安装，不直接引用本目录 |
| `rose-srv6-tutorial/` | [netgroup/rose-srv6-tutorial](https://github.com/netgroup/rose-srv6-tutorial) | Apache-2.0 | Mininet + FRR IS-IS + SRv6 拓扑、nodeconf、Node Manager 集成方式 |
| `maeto/` | [saphalpdyl/Maeto](https://github.com/saphalpdyl/Maeto) | Apache-2.0 | UI/QoS/SLA/PCE 设计参考；Go + Elixir + Containerlab，**不是 Mininet 项目** |

可选（脚本中注释掉了）：

| 目录 | 上游 | 许可证 | 用途 |
|---|---|---|---|
| `sflow-mininet-dashboard/` | [sflow-rt/mininet-dashboard](https://github.com/sflow-rt/mininet-dashboard) | MIT（应用代码） | 实时 flow/weathermap 参考；依赖 OVS sFlow，不是 SRv6 主方案 |

## 获取方式

```bash
./scripts/fetch-references.sh
```

脚本优先使用 `git clone --depth 1`；如果 GitHub git 连接被重置，会自动回退到
codeload tarball（`tar.gz`）。可重复执行；已存在的目录会跳过。

当前快照（2026-11-22 拉取）：

| 目录 | 版本/分支 | 获取方式 |
|---|---|---|
| `mininet/` | `master` 快照（2.3.1b4 基线） | git clone |
| `ipmininet/` | `v1.3.1` tag | tarball |
| `rose-srv6-tutorial/` | `master` 快照 | tarball |
| `maeto/` | `main` 快照 | tarball |

tarball 快照不包含 `.git` 元数据；需要精确 commit 时，用上游仓库的 tag/commit 重新拉取。

## 手动 ZIP 导入

如果 GitHub 网页能下 ZIP、但脚本拉不下来：

```bash
# 下载后解压导入（脚本会去掉 ZIP 顶层目录）
./scripts/import-reference.sh mininet ~/Downloads/mininet-master.zip
./scripts/import-reference.sh ipmininet ~/Downloads/ipmininet-1.3.1.zip
./scripts/import-reference.sh rose-srv6-tutorial ~/Downloads/rose-srv6-tutorial-master.zip
./scripts/import-reference.sh maeto ~/Downloads/Maeto-main.zip
```

ZIP 地址：

- `https://github.com/mimi-net/mininet/archive/refs/heads/master.zip`
- `https://github.com/mimi-net/ipmininet/archive/refs/tags/v1.3.1.zip`
- `https://github.com/netgroup/rose-srv6-tutorial/archive/refs/heads/master.zip`
- `https://github.com/saphalpdyl/Maeto/archive/refs/heads/main.zip`

## 使用规则

1. **只读**：不要修改 `references/` 下的代码；需要改动时复制到本项目对应目录并说明来源。
2. **不要执行**：参考项目可能安装系统依赖、启动容器或修改网络，未评估前不要在宿主机运行。
3. **不要提交**：本目录已被 `.gitignore` 忽略。
4. **许可证**：IPMininet 是 GPL-2.0；Maeto/ROSE 是 Apache-2.0。复制代码前先确认许可证兼容性，并在 `docs/REFERENCES.md` 记录来源。
5. **版本**：参考项目是快照，不是依赖；真正运行时依赖在 `backend/` 的依赖清单中固定版本。

## 看什么

- **IPMininet**：`ipmininet/srv6.py`、`ipmininet/link.py`、`docs/tc.rst`、`docs/srv6.rst`、`ipmininet/examples/`。
- **ROSE tutorial**：`nets/8r-1c-in-band-isis/`、`isis8d.py`、`nodeconf/r*/start.sh`、`nodeconf/r*/zebra.conf`、`nodeconf/r*/isisd.conf`。
- **Maeto**：`README.md`、`services/maeto-pane/Maeto.design.md`、`services/maeto-pane/assets/js/topology.js`、`docs/images/screenshots/`、`clab/topologies/eight-pop.yaml`。
