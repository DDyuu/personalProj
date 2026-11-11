-- M6 应付最小闭环：发票、三单匹配、暂估与语义视图。
-- 追加型迁移：不修改已有业务表，只新增 ap_* 表与 v_ap_* 视图。

CREATE TABLE IF NOT EXISTS erp.ap_invoice (
  id              bigserial PRIMARY KEY,
  invoice_no      varchar(64) NOT NULL,
  supplier_id     bigint      NOT NULL REFERENCES erp.md_supplier(id),
  po_id           bigint      NOT NULL REFERENCES erp.po_order(id),
  invoice_date    date        NOT NULL,
  amount_excl_tax numeric(18,2) NOT NULL DEFAULT 0,
  tax_amount      numeric(18,2) NOT NULL DEFAULT 0,
  amount_total    numeric(18,2) NOT NULL,
  status          varchar(16) NOT NULL DEFAULT 'REGISTERED',
  match_note      text,
  approved_by     bigint,
  approved_at     timestamptz,
  created_by      bigint,
  created_at      timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT uk_ap_invoice_supplier_no UNIQUE (supplier_id, invoice_no),
  CONSTRAINT ck_ap_invoice_status
    CHECK (status IN ('REGISTERED','MATCHED','VARIANCE','EXCEPTION','APPROVED'))
);

CREATE TABLE IF NOT EXISTS erp.ap_invoice_line (
  id          bigserial PRIMARY KEY,
  invoice_id  bigint NOT NULL REFERENCES erp.ap_invoice(id) ON DELETE CASCADE,
  line_no     int    NOT NULL,
  material_id bigint NOT NULL REFERENCES erp.md_material(id),
  po_line_id  bigint REFERENCES erp.po_line(id),
  qty         numeric(18,4) NOT NULL,
  unit_price  numeric(18,4) NOT NULL,
  amount      numeric(18,2) NOT NULL,
  CONSTRAINT uk_ap_invoice_line UNIQUE (invoice_id, line_no)
);

CREATE TABLE IF NOT EXISTS erp.ap_match (
  id                 bigserial PRIMARY KEY,
  invoice_id         bigint NOT NULL REFERENCES erp.ap_invoice(id) ON DELETE CASCADE,
  invoice_line_id    bigint NOT NULL REFERENCES erp.ap_invoice_line(id) ON DELETE CASCADE,
  po_line_id         bigint,
  po_qty             numeric(18,4),
  received_qty       numeric(18,4),
  invoiced_qty_prev  numeric(18,4),
  invoice_qty        numeric(18,4) NOT NULL,
  po_price           numeric(18,4),
  invoice_price      numeric(18,4) NOT NULL,
  qty_diff           numeric(18,4),
  price_diff_pct     numeric(8,4),
  amount_diff        numeric(18,2),
  status             varchar(16) NOT NULL,
  reasons            jsonb NOT NULL DEFAULT '[]'::jsonb,
  created_at         timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT uk_ap_match_line UNIQUE (invoice_line_id),
  CONSTRAINT ck_ap_match_status
    CHECK (status IN ('MATCHED','PRICE_VARIANCE','QTY_OVER','NO_RECEIPT','NO_PO_LINE'))
);

CREATE TABLE IF NOT EXISTS erp.ap_accrual (
  id          bigserial PRIMARY KEY,
  period      varchar(7) NOT NULL,
  po_id       bigint NOT NULL REFERENCES erp.po_order(id),
  po_line_id  bigint NOT NULL REFERENCES erp.po_line(id),
  material_id bigint NOT NULL REFERENCES erp.md_material(id),
  supplier_id bigint NOT NULL REFERENCES erp.md_supplier(id),
  qty         numeric(18,4) NOT NULL,
  unit_price  numeric(18,4) NOT NULL,
  amount      numeric(18,2) NOT NULL,
  status      varchar(16) NOT NULL DEFAULT 'OPEN',
  invoice_id  bigint REFERENCES erp.ap_invoice(id),
  settled_at  timestamptz,
  created_at  timestamptz NOT NULL DEFAULT now(),
  updated_at  timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT uk_ap_accrual_period_line UNIQUE (period, po_line_id),
  CONSTRAINT ck_ap_accrual_status CHECK (status IN ('OPEN','SETTLED'))
);

CREATE INDEX IF NOT EXISTS idx_ap_invoice_status ON erp.ap_invoice (status, invoice_date DESC);
CREATE INDEX IF NOT EXISTS idx_ap_invoice_po ON erp.ap_invoice (po_id);
CREATE INDEX IF NOT EXISTS idx_ap_invoice_line_po_line ON erp.ap_invoice_line (po_line_id);
CREATE INDEX IF NOT EXISTS idx_ap_match_invoice ON erp.ap_match (invoice_id);
CREATE INDEX IF NOT EXISTS idx_ap_accrual_period ON erp.ap_accrual (period, status);
CREATE INDEX IF NOT EXISTS idx_ap_accrual_po_line ON erp.ap_accrual (po_line_id, status);

COMMENT ON TABLE erp.ap_invoice IS '供应商发票头；登记时完成三单匹配，差异需人工放行';
COMMENT ON COLUMN erp.ap_invoice.status IS 'MATCHED 自动通过；VARIANCE 价格差异；EXCEPTION 存在阻断；APPROVED 人工放行';
COMMENT ON TABLE erp.ap_match IS '发票行与 PO 行/已过账收货/累计已开票的匹配结果';
COMMENT ON TABLE erp.ap_accrual IS '按期间生成的已收货未开票暂估；发票匹配后结算';

-- 语义视图：Agent 唯一读取入口。
CREATE OR REPLACE VIEW sem.v_ap_invoice AS
SELECT ai.id,
       ai.invoice_no,
       s.code AS supplier_code,
       s.name AS supplier_name,
       o.po_no,
       ai.invoice_date,
       ai.amount_excl_tax,
       ai.tax_amount,
       ai.amount_total,
       ai.status,
       CASE ai.status
            WHEN 'MATCHED'   THEN '已匹配'
            WHEN 'VARIANCE'  THEN '价格差异'
            WHEN 'EXCEPTION' THEN '存在阻断'
            WHEN 'APPROVED'  THEN '已放行'
            ELSE '已登记'
       END AS status_cn,
       (SELECT count(*) FROM erp.ap_invoice_line l WHERE l.invoice_id = ai.id) AS line_count,
       (SELECT count(*) FROM erp.ap_match m
         WHERE m.invoice_id = ai.id AND m.status = 'MATCHED') AS matched_count,
       (SELECT count(*) FROM erp.ap_match m
         WHERE m.invoice_id = ai.id AND m.status = 'PRICE_VARIANCE') AS variance_count,
       (SELECT count(*) FROM erp.ap_match m
         WHERE m.invoice_id = ai.id
           AND m.status IN ('QTY_OVER','NO_RECEIPT','NO_PO_LINE')) AS exception_count,
       ai.match_note,
       ai.approved_by,
       ai.approved_at,
       ai.created_by,
       ai.created_at,
       o.dept_id
FROM erp.ap_invoice ai
JOIN erp.md_supplier s ON s.id = ai.supplier_id
JOIN erp.po_order o ON o.id = ai.po_id;

CREATE OR REPLACE VIEW sem.v_ap_invoice_match AS
SELECT m.id,
       ai.invoice_no,
       ai.invoice_date,
       ai.status AS invoice_status,
       s.name AS supplier_name,
       o.po_no,
       al.line_no,
       mat.code AS material_code,
       mat.name AS material_name,
       m.po_line_id,
       m.po_qty,
       m.received_qty,
       m.invoiced_qty_prev,
       m.invoice_qty,
       (coalesce(m.received_qty, 0) - coalesce(m.invoiced_qty_prev, 0)) AS open_qty,
       m.po_price,
       m.invoice_price,
       m.qty_diff,
       m.price_diff_pct,
       m.amount_diff,
       m.status,
       CASE m.status
            WHEN 'MATCHED'        THEN '匹配'
            WHEN 'PRICE_VARIANCE' THEN '价格差异'
            WHEN 'QTY_OVER'       THEN '数量超开'
            WHEN 'NO_RECEIPT'     THEN '未收货'
            WHEN 'NO_PO_LINE'     THEN '无采购行'
            ELSE m.status
       END AS status_cn,
       m.reasons,
       o.dept_id
FROM erp.ap_match m
JOIN erp.ap_invoice ai ON ai.id = m.invoice_id
JOIN erp.ap_invoice_line al ON al.id = m.invoice_line_id
JOIN erp.md_material mat ON mat.id = al.material_id
JOIN erp.md_supplier s ON s.id = ai.supplier_id
JOIN erp.po_order o ON o.id = ai.po_id;

CREATE OR REPLACE VIEW sem.v_ap_accrual AS
SELECT a.id,
       a.period,
       o.po_no,
       s.code AS supplier_code,
       s.name AS supplier_name,
       mat.code AS material_code,
       mat.name AS material_name,
       a.qty,
       a.unit_price,
       a.amount,
       a.status,
       CASE a.status
            WHEN 'OPEN'    THEN '未结算'
            WHEN 'SETTLED' THEN '已结算'
            ELSE a.status
       END AS status_cn,
       ai.invoice_no AS settled_invoice_no,
       a.settled_at,
       a.created_at,
       o.dept_id
FROM erp.ap_accrual a
JOIN erp.po_order o ON o.id = a.po_id
JOIN erp.md_supplier s ON s.id = a.supplier_id
JOIN erp.md_material mat ON mat.id = a.material_id
LEFT JOIN erp.ap_invoice ai ON ai.id = a.invoice_id;

-- 只读授权。
GRANT USAGE ON SCHEMA sem TO erp_agent_ro;
GRANT SELECT ON sem.v_ap_invoice, sem.v_ap_invoice_match, sem.v_ap_accrual TO erp_agent_ro;
-- M5 遗留：TrackTools 直接查询库存流水，需要基础表只读授权。
GRANT SELECT ON erp.st_movement TO erp_agent_ro;

-- 元数据字典：让 NL2SQL 能召回应付口径。
INSERT INTO meta.table_catalog
  (schema_name, table_name, name_cn, description, grain, domain, row_scope_column)
VALUES
  ('sem','v_ap_invoice',       '应付发票',   '供应商发票头，含匹配状态与差异计数', '一行一张发票', 'finance', 'dept_id'),
  ('sem','v_ap_invoice_match', '发票匹配明细', '发票行与采购行、已过账收货、累计已开票的对比', '一行一个发票行', 'finance', 'dept_id'),
  ('sem','v_ap_accrual',       '应付暂估',   '按期间生成的已收货未开票暂估', '一行一个期间采购行', 'finance', 'dept_id')
ON CONFLICT (schema_name, table_name) DO NOTHING;

INSERT INTO meta.column_catalog
  (table_name, column_name, name_cn, synonyms, data_type, unit, is_sensitive)
VALUES
  ('v_ap_invoice','invoice_no','发票号', ARRAY['发票编号','票据号'], 'varchar','',false),
  ('v_ap_invoice','supplier_name','供应商名称', ARRAY['供应商','厂家'], 'varchar','',false),
  ('v_ap_invoice','po_no','采购单号', ARRAY['订单号','PO号'], 'varchar','',false),
  ('v_ap_invoice','invoice_date','发票日期', ARRAY['开票日期','票据日期'], 'date','',false),
  ('v_ap_invoice','amount_total','价税合计', ARRAY['发票金额','应付金额'], 'numeric','元',true),
  ('v_ap_invoice','status_cn','发票状态', ARRAY['匹配状态','状态'], 'varchar','',false),
  ('v_ap_invoice_match','price_diff_pct','价格差异率', ARRAY['价差率','单价偏差'], 'numeric','%',false),
  ('v_ap_invoice_match','amount_diff','价差金额', ARRAY['差异金额','价差'], 'numeric','元',true),
  ('v_ap_invoice_match','open_qty','剩余可开票数量', ARRAY['可开票数量','剩余数量'], 'numeric','',false),
  ('v_ap_accrual','period','暂估期间', ARRAY['会计期间','月份'], 'varchar','',false),
  ('v_ap_accrual','po_no','采购单号', ARRAY['订单号','PO号'], 'varchar','',false),
  ('v_ap_accrual','supplier_name','供应商名称', ARRAY['供应商','厂家'], 'varchar','',false),
  ('v_ap_accrual','material_code','物料编码', ARRAY['物料号','料号'], 'varchar','',false),
  ('v_ap_accrual','material_name','物料名称', ARRAY['品名','物料'], 'varchar','',false),
  ('v_ap_accrual','qty','暂估数量', ARRAY['未开票数量'], 'numeric','',false),
  ('v_ap_accrual','unit_price','采购单价', ARRAY['单价','采购价'], 'numeric','元',false),
  ('v_ap_accrual','amount','暂估金额', ARRAY['暂估应付','预估金额'], 'numeric','元',true),
  ('v_ap_accrual','status','暂估状态', ARRAY['状态'], 'varchar','',false)
ON CONFLICT (table_name, column_name) DO NOTHING;

INSERT INTO meta.metric (code, name_cn, sql_expr, grain, definition_note)
VALUES
  ('ap_accrual_amount', '暂估应付金额',
   'sum(amount) filter (where status = ''OPEN'')', 'period',
   '期间内已过账收货但尚未开票的数量乘以采购单价，取自 v_ap_accrual')
ON CONFLICT (code) DO NOTHING;
