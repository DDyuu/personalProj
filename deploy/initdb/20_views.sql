CREATE VIEW sem.v_purchase_order AS
SELECT o.id,
       o.po_no,
       s.code AS supplier_code,
       s.name AS supplier_name,
       o.order_date,
       o.expected_date,
       o.status,
       o.total_amount,
       o.dept_id,
       count(l.id)              AS line_count,
       coalesce(sum(l.qty), 0)  AS total_qty,
       coalesce(sum(l.received_qty), 0) AS received_qty
FROM erp.po_order o
JOIN erp.md_supplier s ON s.id = o.supplier_id
LEFT JOIN erp.po_line l ON l.po_id = o.id
GROUP BY o.id, o.po_no, s.code, s.name, o.order_date, o.expected_date,
         o.status, o.total_amount, o.dept_id;

CREATE VIEW sem.v_purchase_order_line AS
SELECT l.id,
       o.po_no,
       l.line_no,
       m.code AS material_code,
       m.name AS material_name,
       m.spec,
       m.unit,
       l.qty,
       l.received_qty,
       (l.qty - l.received_qty) AS open_qty,
       l.unit_price,
       l.amount,
       o.order_date,
       o.status,
       o.dept_id
FROM erp.po_line l
JOIN erp.po_order o ON o.id = l.po_id
JOIN erp.md_material m ON m.id = l.material_id;

CREATE VIEW sem.v_receipt AS
SELECT r.id,
       r.grn_no,
       o.po_no,
       s.name AS supplier_name,
       r.receipt_date,
       w.name AS warehouse_name,
       r.status,
       r.dept_id,
       coalesce(sum(gl.qty), 0) AS received_qty,
       coalesce(sum(gl.qty * gl.unit_price), 0) AS received_amount
FROM erp.grn_receipt r
JOIN erp.po_order o ON o.id = r.po_id
JOIN erp.md_supplier s ON s.id = o.supplier_id
JOIN erp.md_warehouse w ON w.id = r.warehouse_id
LEFT JOIN erp.grn_line gl ON gl.grn_id = r.id
GROUP BY r.id, r.grn_no, o.po_no, s.name, r.receipt_date, w.name, r.status, r.dept_id;

CREATE VIEW sem.v_inventory_batch AS
SELECT b.id,
       m.code AS material_code,
       m.name AS material_name,
       w.code AS warehouse_code,
       w.name AS warehouse_name,
       b.batch_no,
       b.qty_on_hand,
       b.unit_cost,
       round(b.qty_on_hand * b.unit_cost, 2) AS amount,
       b.in_date,
       (current_date - b.in_date) AS age_days,
       b.last_move_date,
       w.dept_id
FROM erp.st_batch b
JOIN erp.md_material m ON m.id = b.material_id
JOIN erp.md_warehouse w ON w.id = b.warehouse_id
WHERE b.qty_on_hand > 0;

CREATE VIEW sem.v_stock_movement AS
SELECT mv.id,
       m.code AS material_code,
       m.name AS material_name,
       w.code AS warehouse_code,
       w.dept_id,
       mv.move_type,
       mv.qty,
       mv.unit_cost,
       round(mv.qty * mv.unit_cost, 2) AS amount,
       mv.ref_type,
       mv.ref_id,
       mv.occurred_at
FROM erp.st_movement mv
JOIN erp.md_material m ON m.id = mv.material_id
LEFT JOIN erp.st_batch b ON b.id = mv.batch_id
LEFT JOIN erp.md_warehouse w ON w.id = b.warehouse_id;

CREATE VIEW sem.v_inventory_turnover AS
WITH outbound AS (
  SELECT date_trunc('month', mv.occurred_at)::date AS stat_month,
         mv.material_id,
         sum(mv.qty * mv.unit_cost) AS out_cost
  FROM erp.st_movement mv
  WHERE mv.move_type = 'OUT'
  GROUP BY 1, 2
),
avg_stock AS (
  SELECT date_trunc('month', s.stat_date)::date AS stat_month,
         s.material_id,
         sum(s.amount) AS avg_amount
  FROM erp.st_snapshot s
  GROUP BY 1, 2
)
SELECT m.code AS material_code,
       m.name AS material_name,
       o.stat_month,
       round(o.out_cost, 2)  AS outbound_cost,
       round(a.avg_amount, 2) AS avg_inventory_cost,
       CASE WHEN a.avg_amount > 0
            THEN round(o.out_cost / a.avg_amount, 2)
            ELSE NULL END AS turnover_ratio
FROM outbound o
JOIN avg_stock a ON a.material_id = o.material_id AND a.stat_month = o.stat_month
JOIN erp.md_material m ON m.id = o.material_id;

CREATE VIEW sem.v_supplier_perf AS
WITH po_stat AS (
  SELECT o.supplier_id,
         o.id AS po_id,
         o.expected_date,
         o.total_amount,
         (SELECT min(r.receipt_date)
          FROM erp.grn_receipt r
          WHERE r.po_id = o.id) AS first_receipt_date
  FROM erp.po_order o
)
SELECT s.code AS supplier_code,
       s.name AS supplier_name,
       count(p.po_id) AS po_count,
       count(p.first_receipt_date) AS received_po_count,
       count(*) FILTER (WHERE p.first_receipt_date IS NOT NULL
                          AND p.expected_date IS NOT NULL
                          AND p.first_receipt_date <= p.expected_date) AS on_time_count,
       CASE WHEN count(p.first_receipt_date) > 0
            THEN round(
              count(*) FILTER (WHERE p.expected_date IS NOT NULL
                                 AND p.first_receipt_date <= p.expected_date)::numeric
              / count(p.first_receipt_date), 4)
            ELSE NULL END AS on_time_rate,
       round(coalesce(sum(p.total_amount), 0), 2) AS total_amount
FROM erp.md_supplier s
LEFT JOIN po_stat p ON p.supplier_id = s.id
GROUP BY s.code, s.name;

CREATE VIEW sem.v_material_slow_moving AS
WITH last_out AS (
  SELECT material_id, max(occurred_at) AS last_out_at
  FROM erp.st_movement
  WHERE move_type = 'OUT'
  GROUP BY material_id
),
stock AS (
  SELECT material_id,
         sum(qty_on_hand) AS qty,
         sum(qty_on_hand * unit_cost) AS amount,
         min(in_date) AS earliest_in_date
  FROM erp.st_batch
  WHERE qty_on_hand > 0
  GROUP BY material_id
)
SELECT m.code AS material_code,
       m.name AS material_name,
       s.qty AS qty_on_hand,
       s.amount AS inventory_amount,
       l.last_out_at,
       CASE WHEN l.last_out_at IS NULL
            THEN (current_date - s.earliest_in_date)
            ELSE (current_date - l.last_out_at::date) END AS days_since_last_out
FROM erp.md_material m
JOIN stock s ON s.material_id = m.id
LEFT JOIN last_out l ON l.material_id = m.id
WHERE coalesce(current_date - l.last_out_at::date,
               current_date - s.earliest_in_date) >= 90;
