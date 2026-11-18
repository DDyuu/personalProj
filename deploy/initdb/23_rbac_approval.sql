-- RBAC 权限码、敏感操作审批与用户操作日志。
-- 该脚本可重复执行：新库由 initdb 自动执行，已有库可手工 psql 执行一次。

CREATE TABLE IF NOT EXISTS erp.sys_permission (
  code              varchar(64) PRIMARY KEY,
  name              varchar(64) NOT NULL,
  module            varchar(32) NOT NULL,
  risk_level        varchar(8)  NOT NULL,
  approval_required boolean     NOT NULL DEFAULT false,
  admin_only        boolean     NOT NULL DEFAULT false,
  created_at        timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT ck_permission_risk CHECK (risk_level IN ('READ', 'DRAFT', 'WRITE'))
);

CREATE TABLE IF NOT EXISTS erp.sys_role_permission (
  role_id         bigint      NOT NULL REFERENCES erp.sys_role(role_id),
  permission_code varchar(64) NOT NULL REFERENCES erp.sys_permission(code),
  PRIMARY KEY (role_id, permission_code)
);

INSERT INTO erp.sys_permission (code, name, module, risk_level, approval_required, admin_only) VALUES
  ('po.read',              '查看采购单',       'purchase',  'READ',  false, false),
  ('po.create',            '创建采购单草稿',   'purchase',  'DRAFT', false, false),
  ('po.approve',           '审批采购单',       'purchase',  'WRITE', true,  false),
  ('grn.read',             '查看收货单',       'receipt',   'READ',  false, false),
  ('grn.create_draft',     '生成收货草稿',     'receipt',   'DRAFT', false, false),
  ('grn.post',             '收货单过账',       'receipt',   'WRITE', true,  false),
  ('inventory.read',       '查看库存',         'inventory', 'READ',  false, false),
  ('inventory.adjust',     '库存调整',         'inventory', 'WRITE', true,  false),
  ('ap.invoice.read',      '查看应付发票',     'ap',        'READ',  false, false),
  ('ap.invoice.create',    '登记应付发票',     'ap',        'DRAFT', false, false),
  ('ap.invoice.release',   '放行应付发票',     'ap',        'WRITE', true,  false),
  ('ap.accrual.generate',  '生成应计',         'ap',        'WRITE', true,  false),
  ('entry.draft.confirm',  '确认录入草稿',     'entry',     'DRAFT', false, false),
  ('supplier.risk.read',   '查看供应商风险',   'supplier',  'READ',  false, false),
  ('supplier.risk.review', '供应商风险复核',   'supplier',  'WRITE', false, true),
  ('agent.ask',            '问数',             'agent',     'READ',  false, false),
  ('agent.track',          '单据追踪',         'agent',     'READ',  false, false),
  ('agent.entry.draft',    '对话录入抽取',     'agent',     'DRAFT', false, false),
  ('approval.request',     '发起审批',         'approval',  'DRAFT', false, false),
  ('approval.decide',      '审批敏感操作',     'approval',  'WRITE', false, true),
  ('audit.read',           '查看审计记录',     'audit',     'READ',  false, true),
  ('rbac.manage',          '管理角色与权限',   'rbac',      'WRITE', false, true)
ON CONFLICT (code) DO NOTHING;

-- admin：全部权限
INSERT INTO erp.sys_role_permission (role_id, permission_code)
SELECT r.role_id, p.code
FROM erp.sys_role r
CROSS JOIN erp.sys_permission p
WHERE r.role_key = 'admin'
ON CONFLICT DO NOTHING;

-- buyer：全部读 + 草稿写 + 发起审批；不含任何需要审批或 admin_only 的写权限
INSERT INTO erp.sys_role_permission (role_id, permission_code)
SELECT r.role_id, p.code
FROM erp.sys_role r
CROSS JOIN erp.sys_permission p
WHERE r.role_key = 'buyer'
  AND (p.risk_level IN ('READ', 'DRAFT') OR p.code = 'approval.request')
  AND p.admin_only = false
  AND p.approval_required = false
ON CONFLICT DO NOTHING;

CREATE TABLE IF NOT EXISTS erp.approval_request (
  id               bigserial PRIMARY KEY,
  source           varchar(8)  NOT NULL,
  permission_code  varchar(64) NOT NULL REFERENCES erp.sys_permission(code),
  action_type      varchar(64) NOT NULL,
  target_type      varchar(32) NOT NULL,
  target_id        varchar(64),
  payload          jsonb       NOT NULL,
  payload_digest   text,
  reason           text,
  status           varchar(16) NOT NULL DEFAULT 'pending',
  requested_by     bigint      NOT NULL,
  decided_by       bigint,
  decided_at       timestamptz,
  decision_note    text,
  executed_at      timestamptz,
  execution_result jsonb,
  error            text,
  created_at       timestamptz NOT NULL DEFAULT now(),
  expires_at       timestamptz,
  CONSTRAINT ck_approval_source CHECK (source IN ('ui', 'agent', 'mcp')),
  CONSTRAINT ck_approval_status CHECK (status IN
    ('pending', 'approved', 'rejected', 'expired', 'executing', 'executed', 'failed'))
);

CREATE INDEX IF NOT EXISTS idx_approval_status ON erp.approval_request (status, created_at);
CREATE INDEX IF NOT EXISTS idx_approval_requester ON erp.approval_request (requested_by, created_at);

CREATE TABLE IF NOT EXISTS erp.biz_operation_log (
  id              bigserial PRIMARY KEY,
  user_id         bigint      NOT NULL,
  source          varchar(8)  NOT NULL DEFAULT 'ui',
  permission_code varchar(64) NOT NULL,
  operation       varchar(64) NOT NULL,
  target_type     varchar(32),
  target_id       varchar(64),
  params          jsonb,
  result_status   varchar(16) NOT NULL,
  error           text,
  approval_id     bigint,
  run_id          uuid,
  created_at      timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT ck_operation_source CHECK (source IN ('ui', 'agent', 'mcp'))
);

CREATE INDEX IF NOT EXISTS idx_operation_user_time ON erp.biz_operation_log (user_id, created_at);
CREATE INDEX IF NOT EXISTS idx_operation_permission ON erp.biz_operation_log (permission_code, created_at);
