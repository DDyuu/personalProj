# M5：多步业务追踪 Spec

## Why

M1-M4 分别交付了自然语言取数、单据录入、异常归因三个场景，但都是单步或固定流水线。用户真实业务问题常需要跨多个数据源、并行调查才能回答——例如「PO-2024-0157 卡在哪了」需同时查 PO 状态、收货记录、库存、供应商交付。M5 引入 Agent 循环 + 并行分支（规格 7.4），复用前四场全部工具，交付真正的规划与工具编排能力。

## What Changes

- **Python agent-svc**：新增追踪 LangGraph 子图，支持并行工具调用（Send）、最大步数/超时控制、歧义澄清回问。
- **Java erp-admin**：新增追踪查询入口，对接 agent-svc。
- **桌面端**：新增追踪 Tab，展示追踪过程（tool call 历史）与最终报告。
- **评测**：新增追踪场景评测集与离线可跑的 eval 脚本。
- **MCP**：可选，新增 `track_business` 工具暴露追踪能力。

## Impact

- Affected specs：场景 4 多步追踪（规格 7.4）、Agent 技术选型（规格 8.1）
- Affected code：
  - 新增：`agent-svc/app/track/` 子图、状态、工具；Java 追踪入口；桌面端追踪视图；评测集
  - 修改：`agent-svc/app/main.py` 注册追踪路由；`desktop/src/App.vue` 加 Tab

---

## ADDED Requirements

### Requirement: 多步业务追踪子图

系统 SHALL 提供一个 LangGraph StateGraph 子图，处理「带具体业务对象标识的跨域查询」（如 PO 号、物料号、GRN 号），并返回结构化追踪报告。

#### Scenario: PO 追踪无歧义
- **WHEN** 用户问「PO-2024-0157 卡在哪了」
- **THEN** 子图进入路由 → 规划节点，根据 PO 号并行调用 3-4 个工具（查 PO 头/行、查收货记录、查库存、查供应商），在规定步数内汇总为追踪报告

#### Scenario: PO 号歧义
- **WHEN** 用户问「PO-0157 卡在哪了」且数据库中存在多个匹配
- **THEN** 系统返回候选列表让用户选择，不启动子图；用户选择后才开始追踪

#### Scenario: 最大步数与超时
- **WHEN** 子图在 N 步内（默认 10）未收敛
- **THEN** 系统返回已收集的部分信息 + 「未完成」标记，不无限循环

#### Scenario: 工具并行调用
- **WHEN** 规划节点同时决定调用多个互不依赖的工具
- **THEN** 系统并行调用（LangGraph Send API），超时 15s，失败工具返回 error 不阻断其他结果

### Requirement: 追踪报告结构

追踪输出 SHALL 为以下 JSON 结构，桌面端逐节点展示：

```json
{
  "target": {"type": "po|grn|material|...", "ref": "PO-2024-0157"},
  "status": "traced|partial|unresolved",
  "timeline": [
    {"time": "2024-10-01", "event": "PO 审批通过", "source": "po_status"}
  ],
  "blockers": [
    {"step": "未收货的 PO 行", "detail": "行 M-0231 数量 100 未入库"}
  ],
  "next_actions": ["催供应商发货", "检查库存替代品"],
  "tool_call_history": [
    {"step": 1, "tool": "get_purchase_order", "args": {"po_no": "..."}, "ok": true}
  ]
}
```

### Requirement: 追踪入口与权限

系统 SHALL 在 `/api/agent/track` 提供追踪入口：
- 路由识别业务对象标识（PO-/GRN-/MAT- 前缀 + 数字编号），否则走 NL2SQL 对话
- 用户身份与数据范围只从 JWT 解析
- 审计 run 记录完整 tool_call_history

### Requirement: 桌面端追踪视图

桌面端 SHALL 在登录后提供三个 Tab：智能问数 / 单据录入 / 业务追踪。追踪视图展示：
- 输入框（支持 PO/GRN/物料号或自然语言）
- 追踪过程（tool_call_history 逐节点展示，耗时标注）
- 最终追踪报告（时间线 + 阻断点 + 建议动作）

---

## MODIFIED Requirements

### Requirement: Agent 安全（规格 8.2）

在已有「最大步数 / token 预算 / 超时」基础上，并行分支增加工具级超时（每个 Send 工具独立 15s，不阻塞全局 30s 总超时）。

### Requirement: MCP 能力出口（规格 9）

可选：在 MCP Server 注册 `track_business` 工具，风险等级 TRACE（只读，不写业务表），输入业务对象标识、输出追踪报告。

---

## REMOVED Requirements

无。
