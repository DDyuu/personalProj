CREATE TABLE erp.po_order (
  id               bigserial PRIMARY KEY,
  po_no            varchar(32) NOT NULL UNIQUE,
  supplier_id      bigint      NOT NULL REFERENCES erp.md_supplier(id),
  order_date       date        NOT NULL,
  expected_date    date,
  status           varchar(16) NOT NULL DEFAULT 'DRAFT',
  total_amount     numeric(18,2) NOT NULL DEFAULT 0,
  dept_id          bigint,
  created_by       bigint,
  created_by_agent boolean     NOT NULL DEFAULT false,
  created_at       timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE erp.po_line (
  id           bigserial PRIMARY KEY,
  po_id        bigint NOT NULL REFERENCES erp.po_order(id) ON DELETE CASCADE,
  line_no      int    NOT NULL,
  material_id  bigint NOT NULL REFERENCES erp.md_material(id),
  qty          numeric(18,4) NOT NULL,
  received_qty numeric(18,4) NOT NULL DEFAULT 0,
  unit_price   numeric(18,4) NOT NULL,
  amount       numeric(18,2) NOT NULL,
  UNIQUE (po_id, line_no)
);

CREATE TABLE erp.grn_receipt (
  id               bigserial PRIMARY KEY,
  grn_no           varchar(32) NOT NULL UNIQUE,
  po_id            bigint      NOT NULL REFERENCES erp.po_order(id),
  receipt_date     date        NOT NULL,
  warehouse_id     bigint      NOT NULL REFERENCES erp.md_warehouse(id),
  status           varchar(16) NOT NULL DEFAULT 'DRAFT',
  dept_id          bigint,
  created_by       bigint,
  created_by_agent boolean     NOT NULL DEFAULT false,
  created_at       timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE erp.grn_line (
  id          bigserial PRIMARY KEY,
  grn_id      bigint NOT NULL REFERENCES erp.grn_receipt(id) ON DELETE CASCADE,
  po_line_id  bigint NOT NULL REFERENCES erp.po_line(id),
  material_id bigint NOT NULL REFERENCES erp.md_material(id),
  qty         numeric(18,4) NOT NULL,
  batch_no    varchar(32) NOT NULL,
  unit_price  numeric(18,4) NOT NULL
);

CREATE INDEX idx_po_order_date ON erp.po_order (order_date);
CREATE INDEX idx_grn_receipt_date ON erp.grn_receipt (receipt_date);
