"""生成 12 个月的采购、收货、库存与月度快照演示数据。

用法:
    python deploy/seed/generate.py --dsn "postgresql://erp_admin:change_me_admin@localhost:5432/erp"
"""

import argparse
import random
from datetime import date, timedelta

import psycopg

MATERIALS = [
    ("M-0101", "内六角螺栓", "M8x20", "个", "紧固件"),
    ("M-0102", "内六角螺栓", "M10x30", "个", "紧固件"),
    ("M-0201", "深沟球轴承", "6204-2RS", "个", "轴承"),
    ("M-0202", "深沟球轴承", "6206-2RS", "个", "轴承"),
    ("M-0301", "铝板", "6061-T6 2mm", "张", "板材"),
    ("M-0302", "铝板", "6061-T6 5mm", "张", "板材"),
    ("M-0401", "伺服电机", "400W", "台", "电气"),
    ("M-0402", "接近开关", "M18 NPN", "个", "电气"),
    ("M-0501", "同步带", "HTD-5M-800", "条", "传动"),
    ("M-0502", "直线导轨", "HGR20-1000", "根", "传动"),
]

SUPPLIERS = [
    ("S-001", "华东紧固件有限公司"),
    ("S-002", "精工轴承销售中心"),
    ("S-003", "南方金属材料"),
    ("S-004", "启明电气"),
]

WAREHOUSES = [
    ("W-01", "原料仓"),
    ("W-02", "备件仓"),
]

# 刻意保留两个物料作为呆滞样本：只在期初采购、且从不发生出库，
# 使 sem.v_material_slow_moving 有可演示的数据，供 M3 异常归因使用。
DORMANT_MATERIALS = {"M-0402", "M-0501"}
DORMANT_CUTOFF_DAYS = 120


def month_ends(start: date, today: date) -> list[date]:
    """返回 start 到 today 之间每个自然月的月末日期，不含晚于 today 的日期。"""
    result: list[date] = []
    year, month = start.year, start.month
    while True:
        if month == 12:
            last = date(year, 12, 31)
            next_first = date(year + 1, 1, 1)
        else:
            next_first = date(year, month + 1, 1)
            last = next_first - timedelta(days=1)
        if next_first > today:
            if last <= today:
                result.append(last)
            return result
        result.append(last)
        year, month = next_first.year, next_first.month


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dsn", required=True)
    parser.add_argument("--months", type=int, default=12)
    args = parser.parse_args()

    random.seed(20261110)
    today = date.today()
    start = today - timedelta(days=30 * args.months)

    with psycopg.connect(args.dsn) as conn:
        with conn.cursor() as cur:
            cur.execute("TRUNCATE erp.st_snapshot, erp.st_movement, erp.st_batch, "
                        "erp.grn_line, erp.grn_receipt, erp.po_line, erp.po_order, "
                        "erp.md_material, erp.md_supplier, erp.md_warehouse RESTART IDENTITY CASCADE")

            cur.executemany(
                "INSERT INTO erp.md_material (code, name, spec, unit, category, safety_stock) "
                "VALUES (%s,%s,%s,%s,%s,%s)",
                [(c, n, s, u, cat, 50) for c, n, s, u, cat in MATERIALS],
            )
            cur.executemany(
                "INSERT INTO erp.md_supplier (code, name, contact, payment_terms) "
                "VALUES (%s,%s,%s,%s)",
                [(c, n, "王经理", "NET30") for c, n in SUPPLIERS],
            )
            cur.executemany(
                "INSERT INTO erp.md_warehouse (code, name, dept_id) VALUES (%s,%s,%s)",
                [(c, n, 1) for c, n in WAREHOUSES],
            )

            cur.execute("SELECT code, id FROM erp.md_material")
            material_ids = dict(cur.fetchall())
            cur.execute("SELECT id FROM erp.md_supplier ORDER BY id")
            supplier_ids = [r[0] for r in cur.fetchall()]
            cur.execute("SELECT id FROM erp.md_warehouse ORDER BY id")
            warehouse_ids = [r[0] for r in cur.fetchall()]

            po_seq = 0
            grn_seq = 0
            batch_seq = 0
            batches: list[dict] = []
            day = start

            while day <= today:
                po_seq += 1
                supplier_id = random.choice(supplier_ids)
                po_no = f"PO{day:%Y%m%d}{po_seq:04d}"
                expected = day + timedelta(days=random.randint(7, 30))
                cur.execute(
                    "INSERT INTO erp.po_order (po_no, supplier_id, order_date, expected_date, "
                    "status, dept_id) VALUES (%s,%s,%s,%s,'APPROVED',1) RETURNING id",
                    (po_no, supplier_id, day, expected),
                )
                po_id = cur.fetchone()[0]

                total = 0
                cutoff_day = start + timedelta(days=DORMANT_CUTOFF_DAYS)
                candidates = [m for m in MATERIALS
                              if day <= cutoff_day or m[0] not in DORMANT_MATERIALS]
                picks = random.sample(candidates, k=random.randint(1, min(3, len(candidates))))
                for line_no, (code, _name, _spec, _unit, _cat) in enumerate(picks, start=1):
                    qty = random.randint(20, 200)
                    price = round(random.uniform(5, 400), 2)
                    amount = round(qty * price, 2)
                    total += amount
                    cur.execute(
                        "INSERT INTO erp.po_line (po_id, line_no, material_id, qty, "
                        "received_qty, unit_price, amount) VALUES (%s,%s,%s,%s,0,%s,%s) "
                        "RETURNING id",
                        (po_id, line_no, material_ids[code], qty, price, amount),
                    )
                    po_line_id = cur.fetchone()[0]

                    if random.random() < 0.8 and expected <= today:
                        grn_seq += 1
                        receive_day = expected + timedelta(days=random.randint(-3, 6))
                        receive_day = min(receive_day, today)
                        grn_no = f"GRN{receive_day:%Y%m%d}{grn_seq:04d}"
                        warehouse_id = random.choice(warehouse_ids)
                        cur.execute(
                            "INSERT INTO erp.grn_receipt (grn_no, po_id, receipt_date, "
                            "warehouse_id, status, dept_id) VALUES (%s,%s,%s,%s,'POSTED',1) "
                            "RETURNING id",
                            (grn_no, po_id, receive_day, warehouse_id),
                        )
                        grn_id = cur.fetchone()[0]
                        batch_seq += 1
                        batch_no = f"B{receive_day:%Y%m%d}{batch_seq:05d}"
                        cur.execute(
                            "INSERT INTO erp.grn_line (grn_id, po_line_id, material_id, qty, "
                            "batch_no, unit_price) VALUES (%s,%s,%s,%s,%s,%s)",
                            (grn_id, po_line_id, material_ids[code], qty, batch_no, price),
                        )
                        out_qty = 0.0
                        out_date = None
                        if code not in DORMANT_MATERIALS and random.random() < 0.7:
                            out_date = min(
                                receive_day + timedelta(days=random.randint(5, 60)), today)
                            out_qty = round(qty * random.uniform(0.2, 0.6), 4)

                        cur.execute(
                            "INSERT INTO erp.st_batch (material_id, warehouse_id, batch_no, "
                            "qty_on_hand, unit_cost, in_date, last_move_date) "
                            "VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING id",
                            (material_ids[code], warehouse_id, batch_no,
                             round(qty - out_qty, 4), price, receive_day,
                             out_date or receive_day),
                        )
                        batch_id = cur.fetchone()[0]
                        cur.execute(
                            "INSERT INTO erp.st_movement (material_id, batch_id, move_type, qty, "
                            "unit_cost, ref_type, ref_id, occurred_at) "
                            "VALUES (%s,%s,'IN',%s,%s,'GRN',%s,%s)",
                            (material_ids[code], batch_id, qty, price, grn_id, receive_day),
                        )
                        if out_qty > 0:
                            cur.execute(
                                "INSERT INTO erp.st_movement (material_id, batch_id, move_type, qty, "
                                "unit_cost, ref_type, occurred_at) "
                                "VALUES (%s,%s,'OUT',%s,%s,'SALE',%s)",
                                (material_ids[code], batch_id, out_qty, price, out_date),
                            )
                        batches.append({
                            "material_id": material_ids[code],
                            "warehouse_id": warehouse_id,
                            "qty_in": qty,
                            "unit_cost": price,
                            "in_date": receive_day,
                            "out_qty": out_qty,
                            "out_date": out_date,
                        })
                        cur.execute(
                            "UPDATE erp.po_line SET received_qty = qty WHERE id = %s",
                            (po_line_id,),
                        )
                        cur.execute(
                            "UPDATE erp.po_order SET total_amount = %s, status = 'RECEIVED' "
                            "WHERE id = %s",
                            (total, po_id),
                        )
                    else:
                        cur.execute(
                            "UPDATE erp.po_order SET total_amount = %s WHERE id = %s",
                            (total, po_id),
                        )
                day += timedelta(days=random.randint(1, 3))

            for stat_date in month_ends(start, today):
                agg: dict[tuple[int, int], list[float]] = {}
                for b in batches:
                    if b["in_date"] > stat_date:
                        continue
                    qty = b["qty_in"]
                    if b["out_date"] is not None and b["out_date"] <= stat_date:
                        qty -= b["out_qty"]
                    if qty <= 0:
                        continue
                    key = (b["material_id"], b["warehouse_id"])
                    cell = agg.setdefault(key, [0.0, 0.0])
                    cell[0] += qty
                    cell[1] += qty * b["unit_cost"]
                for (mid, wid), (qty, amount) in agg.items():
                    cur.execute(
                        "INSERT INTO erp.st_snapshot "
                        "(stat_date, material_id, warehouse_id, qty, amount) "
                        "VALUES (%s,%s,%s,%s,%s)",
                        (stat_date, mid, wid, round(qty, 4), round(amount, 2)),
                    )
        conn.commit()

    print("seeded: materials=%d suppliers=%d warehouses=%d"
          % (len(MATERIALS), len(SUPPLIERS), len(WAREHOUSES)))


if __name__ == "__main__":
    main()
