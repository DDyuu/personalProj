CREATE TABLE erp.st_batch (
  id             bigserial PRIMARY KEY,
  material_id    bigint NOT NULL REFERENCES erp.md_material(id),
  warehouse_id   bigint NOT NULL REFERENCES erp.md_warehouse(id),
  batch_no       varchar(32) NOT NULL,
  qty_on_hand    numeric(18,4) NOT NULL DEFAULT 0,
  unit_cost      numeric(18,4) NOT NULL DEFAULT 0,
  in_date        date NOT NULL,
  last_move_date date,
  UNIQUE (material_id, warehouse_id, batch_no)
);

CREATE TABLE erp.st_movement (
  id          bigserial PRIMARY KEY,
  material_id bigint NOT NULL REFERENCES erp.md_material(id),
  batch_id    bigint REFERENCES erp.st_batch(id),
  move_type   varchar(8) NOT NULL,
  qty         numeric(18,4) NOT NULL,
  unit_cost   numeric(18,4) NOT NULL DEFAULT 0,
  ref_type    varchar(16),
  ref_id      bigint,
  occurred_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT ck_move_type CHECK (move_type IN ('IN','OUT','ADJ'))
);

CREATE TABLE erp.st_snapshot (
  stat_date    date NOT NULL,
  material_id  bigint NOT NULL REFERENCES erp.md_material(id),
  warehouse_id bigint NOT NULL REFERENCES erp.md_warehouse(id),
  qty          numeric(18,4) NOT NULL,
  amount       numeric(18,2) NOT NULL,
  PRIMARY KEY (stat_date, material_id, warehouse_id)
);

CREATE INDEX idx_movement_occurred ON erp.st_movement (occurred_at);
CREATE INDEX idx_movement_material ON erp.st_movement (material_id, occurred_at);
CREATE INDEX idx_snapshot_material ON erp.st_snapshot (material_id, stat_date);
