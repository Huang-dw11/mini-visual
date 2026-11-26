# 跨层测试

这里放需要同时涉及 backend + supervisor + 前端契约的集成测试。

## 原则

- 单元测试放 `backend/tests/` 和 `frontend/src/**/*.spec.ts`；
- 真实 Mininet 测试必须标记 `require_root`，只在 VM 内跑；
- 不在 CI/宿主机跑会改网络的测试；
- 用固定文本样例测试 `tc -s` 解析，不依赖真实环境；
- 契约测试：WS 快照 JSON 能被前端类型/解析器接受。

## 计划

- `test_snapshot_contract.py`：后端快照 → 前端 TS 类型样例；
- `test_tc_parser.py`：`tc -s class` 固定输出解析；
- `test_policy_validation.py`：非法 SID/节点/带宽被拒绝；
- `test_smoke_mininet.py`（`require_root`）：启动 4 路由器拓扑、ping、清理。
