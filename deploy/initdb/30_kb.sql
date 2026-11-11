-- kb：制度条款与归因案例。向量 512 维（bge-small-zh-v1.5）。
-- 写权限：erp_kb_rw 仅限 kb schema（工作记忆，不是业务数据）；
-- erp_agent_ro 只有读权限，且 LLM 生成 SQL 的 guard 白名单不含 kb。
CREATE SCHEMA IF NOT EXISTS kb;

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'erp_kb_rw') THEN
    CREATE ROLE erp_kb_rw LOGIN PASSWORD 'change_me_kb';
  END IF;
END $$;

CREATE TABLE IF NOT EXISTS kb.policy_chunk (
    id         bigserial PRIMARY KEY,
    doc_code   varchar(64)  NOT NULL,
    doc_title  varchar(128) NOT NULL,
    section    varchar(64)  NOT NULL,
    content    text         NOT NULL,
    embedding  vector(512),
    created_at timestamptz  NOT NULL DEFAULT now(),
    UNIQUE (doc_code, section)
);

CREATE TABLE IF NOT EXISTS kb.attribution_case (
    id               bigserial PRIMARY KEY,
    run_id           uuid,
    rule_code        varchar(32) NOT NULL,
    finding          text        NOT NULL,
    suggested_action text,
    embedding        vector(512),
    created_at       timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_policy_embedding
    ON kb.policy_chunk USING hnsw (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS idx_case_embedding
    ON kb.attribution_case USING hnsw (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS idx_policy_content_trgm
    ON kb.policy_chunk USING gin (content gin_trgm_ops);

-- 只读：检索
GRANT USAGE ON SCHEMA kb TO erp_agent_ro;
GRANT SELECT ON kb.policy_chunk, kb.attribution_case TO erp_agent_ro;
-- 工作记忆写入：向量回填与案例归档（仅 kb，最小授权）；
-- 需 SELECT 读回 embedding IS NULL 的未回填行，故含只读权限
GRANT USAGE ON SCHEMA kb TO erp_kb_rw;
GRANT SELECT, INSERT, UPDATE ON kb.policy_chunk, kb.attribution_case TO erp_kb_rw;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA kb TO erp_kb_rw;

-- 规则筛专用的业务表只读授权（guard.py 的 sem 白名单不变，LLM 路径进不来）
GRANT SELECT ON erp.po_order, erp.po_line, erp.grn_receipt, erp.grn_line TO erp_agent_ro;

-- 制度种子：条款粒度直接入库（真实制度导入走管理接口，超 M3 范围）
INSERT INTO kb.policy_chunk (doc_code, doc_title, section, content) VALUES
('POL-PUR-001', '采购管理办法', '3.2 交付管理',
 '采购订单审批后，采购员须跟踪供应商交付进度。预计交付日前 3 日未收到发货通知的，应向供应商发出交付催告；'
 '超过预计交付日 5 日仍未交付的，须升级至采购主管处理，并在系统中登记供应商交付异常。'
 '因供应商交付延误导致生产或项目受影响的，采购主管应组织评估替代供应方案，包括更换供应商、调整订单分配或启用安全库存。'),
('POL-PUR-001', '采购管理办法', '4.1 价格管理',
 '采购收货单价不得高于采购订单单价。确因市场波动需要调价的，须在收货前完成采购订单变更审批。'
 '收货单价与订单单价偏差超过 5% 的，系统标记为价格异常并通知采购主管复核；超过 10% 的，'
 '收货单不得过账，须退回重新确认。'),
('POL-PUR-001', '采购管理办法', '4.3 数量管理',
 '收货数量不得超过采购订单剩余未收数量。超收的收货单系统直接阻断过账。'
 '确需超收的，须先调整采购订单数量并重新审批。'),
('POL-INV-001', '库存管理制度', '5.2 呆滞库存管理',
 '连续 90 天无出库记录且库龄超过 90 天的批次认定为呆滞库存。仓管员每月核对呆滞清单，'
 '会同需求部门确认后续处理方案：继续使用、调剂调拨、折价转售或申请报废。'
 '库龄超过 180 天且确认无需求的，按报废流程处置，报废须经财务与分管副总审批。'),
('POL-INV-001', '库存管理制度', '5.4 库存周转',
 '库存周转率按月监控。单物料月出库成本环比下降超过 60% 且库存金额超过 5000 元的，'
 '列入周转异常清单，由计划员核查需求计划与采购计划是否脱节，必要时冻结该物料的补货下单。'),
('POL-SUP-001', '供应商管理制度', '6.1 供应商绩效',
 '供应商交付及时率与来料合格率按季度评分。交付及时率低于 80% 的供应商列为预警供应商，'
 '新订单分配比例下调；连续两个季度低于 70% 的，启动供应商替换评估。')
ON CONFLICT (doc_code, section) DO NOTHING;
