-- M4 单据录入：Python 只读匹配所需的主数据授权 + HITL 动作查询索引。
-- 只读账号多出的 SELECT 只被确定性匹配代码使用；LLM 生成的 SQL 仍被
-- guard.py 硬编码限制在 sem. 前缀，二者互不影响。
GRANT USAGE ON SCHEMA erp TO erp_agent_ro;
GRANT SELECT ON erp.md_material, erp.md_warehouse, erp.md_supplier TO erp_agent_ro;

CREATE INDEX IF NOT EXISTS idx_agent_action_status
    ON erp.agent_action (status, created_at DESC);

COMMENT ON TABLE erp.agent_action IS
    'HITL 待确认动作；payload 保存抽取草稿，approved 后由 Java 生成 GRN DRAFT';
COMMENT ON COLUMN erp.agent_action.payload IS
    '{"draft": {...}, "result": {"grnId": 1, "grnNo": "GRN-..."}, "rejectReason": "..."}';
