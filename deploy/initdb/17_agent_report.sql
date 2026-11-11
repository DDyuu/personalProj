-- 异常归因报告。UNIQUE(event_id, rule_code, aggregate_id) 是消费幂等的兜底约束：
-- 同一事件（如每日库存快照）可能对多个物料各产出一份同规则报告，聚合维度必须参与唯一键。
CREATE TABLE IF NOT EXISTS erp.agent_report (
    id               bigserial PRIMARY KEY,
    run_id           uuid,
    event_id         uuid        NOT NULL,
    event_type       varchar(64) NOT NULL,
    aggregate_id     varchar(64) NOT NULL,
    rule_code        varchar(32) NOT NULL,
    severity         varchar(8)  NOT NULL DEFAULT 'warn',
    finding          text        NOT NULL,
    evidence         jsonb       NOT NULL DEFAULT '[]',
    hypotheses       jsonb       NOT NULL DEFAULT '[]',
    suggested_action text,
    visible_to_roles text[]      NOT NULL DEFAULT '{}',
    created_at       timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_agent_report_event_rule UNIQUE (event_id, rule_code, aggregate_id)
);

CREATE INDEX idx_agent_report_created ON erp.agent_report (created_at DESC);
CREATE INDEX idx_agent_report_aggregate ON erp.agent_report (aggregate_id);

COMMENT ON TABLE erp.agent_report IS '异常巡检归因报告，由 agent-svc 经内部接口写入';
COMMENT ON COLUMN erp.agent_report.severity IS 'info | warn | critical';

-- Python 只读账号：幂等判重 + 案例召回需要读报告
GRANT USAGE ON SCHEMA erp TO erp_agent_ro;
GRANT SELECT ON erp.agent_report TO erp_agent_ro;
