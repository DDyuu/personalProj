package com.erp.ap.accrual;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.List;
import java.util.Optional;
import java.util.stream.Collectors;

@Repository
public class JdbcApAccrualRepository implements ApAccrualRepository {

    private final JdbcTemplate jdbc;

    public JdbcApAccrualRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    @Override
    public List<ReceivedNotInvoicedRow> receivedNotInvoiced(LocalDate cutoff) {
        return jdbc.query("""
                SELECT pl.po_id, pl.id AS po_line_id, pl.material_id, o.supplier_id, o.dept_id,
                       pl.unit_price,
                       coalesce(r.received_qty, 0) AS received_qty,
                       coalesce(i.invoiced_qty, 0) AS invoiced_qty
                FROM erp.po_line pl
                JOIN erp.po_order o ON o.id = pl.po_id
                LEFT JOIN (
                    SELECT gl.po_line_id, sum(gl.qty) AS received_qty
                    FROM erp.grn_line gl
                    JOIN erp.grn_receipt gr ON gr.id = gl.grn_id
                    WHERE gr.status = 'POSTED' AND gr.receipt_date <= ?
                    GROUP BY gl.po_line_id
                ) r ON r.po_line_id = pl.id
                LEFT JOIN (
                    SELECT al.po_line_id, sum(al.qty) AS invoiced_qty
                    FROM erp.ap_invoice_line al
                    JOIN erp.ap_invoice ai ON ai.id = al.invoice_id
                    WHERE ai.invoice_date <= ?
                    GROUP BY al.po_line_id
                ) i ON i.po_line_id = pl.id
                WHERE coalesce(r.received_qty, 0) > coalesce(i.invoiced_qty, 0)
                ORDER BY pl.id
                """,
                (rs, n) -> new ReceivedNotInvoicedRow(
                        rs.getLong("po_id"),
                        rs.getLong("po_line_id"),
                        rs.getLong("material_id"),
                        rs.getLong("supplier_id"),
                        rs.getLong("dept_id"),
                        rs.getBigDecimal("unit_price"),
                        rs.getBigDecimal("received_qty"),
                        rs.getBigDecimal("invoiced_qty")),
                cutoff, cutoff);
    }

    @Override
    public Optional<AccrualRow> find(String period, long poLineId) {
        List<AccrualRow> rows = jdbc.query(
                "SELECT id, period, po_id, po_line_id, material_id, supplier_id, qty, "
                        + "unit_price, amount, status, invoice_id "
                        + "FROM erp.ap_accrual WHERE period = ? AND po_line_id = ?",
                (rs, n) -> new AccrualRow(
                        rs.getLong("id"),
                        rs.getString("period"),
                        rs.getLong("po_id"),
                        rs.getLong("po_line_id"),
                        rs.getLong("material_id"),
                        rs.getLong("supplier_id"),
                        rs.getBigDecimal("qty"),
                        rs.getBigDecimal("unit_price"),
                        rs.getBigDecimal("amount"),
                        rs.getString("status"),
                        rs.getObject("invoice_id") == null ? null : rs.getLong("invoice_id")),
                period, poLineId);
        return rows.stream().findFirst();
    }

    @Override
    public long insert(String period, ReceivedNotInvoicedRow row, BigDecimal qty, BigDecimal amount) {
        jdbc.update("INSERT INTO erp.ap_accrual "
                        + "(period, po_id, po_line_id, material_id, supplier_id, qty, unit_price, amount) "
                        + "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                period, row.poId(), row.poLineId(), row.materialId(), row.supplierId(),
                qty, row.unitPrice(), amount);
        Long id = jdbc.queryForObject(
                "SELECT id FROM erp.ap_accrual WHERE period = ? AND po_line_id = ?",
                Long.class, period, row.poLineId());
        if (id == null) {
            throw new IllegalStateException("暂估写入后未找到: " + period + "/" + row.poLineId());
        }
        return id;
    }

    @Override
    public void updateOpen(long accrualId, BigDecimal qty, BigDecimal amount) {
        jdbc.update("UPDATE erp.ap_accrual SET qty = ?, amount = ?, updated_at = now() "
                + "WHERE id = ? AND status = 'OPEN'", qty, amount, accrualId);
    }

    @Override
    public List<AccrualView> list(String period, String status, List<Long> deptIds) {
        if (deptIds != null && deptIds.isEmpty()) {
            return List.of();
        }
        StringBuilder sql = new StringBuilder("""
                SELECT a.id, a.period, o.po_no, s.name AS supplier_name,
                       m.code AS material_code, m.name AS material_name,
                       a.qty, a.unit_price, a.amount, a.status,
                       ai.invoice_no AS settled_invoice_no, a.settled_at, o.dept_id
                FROM erp.ap_accrual a
                JOIN erp.po_order o ON o.id = a.po_id
                JOIN erp.md_supplier s ON s.id = a.supplier_id
                JOIN erp.md_material m ON m.id = a.material_id
                LEFT JOIN erp.ap_invoice ai ON ai.id = a.invoice_id
                WHERE 1 = 1
                """);
        List<Object> args = new ArrayList<>();
        if (period != null && !period.isBlank()) {
            sql.append(" AND a.period = ?");
            args.add(period);
        }
        if (status != null && !status.isBlank()) {
            sql.append(" AND a.status = ?");
            args.add(status);
        }
        if (deptIds != null) {
            sql.append(" AND o.dept_id IN (")
                    .append(deptIds.stream().map(x -> "?").collect(Collectors.joining(",")))
                    .append(")");
            args.addAll(deptIds);
        }
        sql.append(" ORDER BY a.period DESC, a.id DESC LIMIT 500");
        return jdbc.query(sql.toString(),
                (rs, n) -> new AccrualView(
                        rs.getLong("id"),
                        rs.getString("period"),
                        rs.getString("po_no"),
                        rs.getString("supplier_name"),
                        rs.getString("material_code"),
                        rs.getString("material_name"),
                        rs.getBigDecimal("qty"),
                        rs.getBigDecimal("unit_price"),
                        rs.getBigDecimal("amount"),
                        rs.getString("status"),
                        rs.getString("settled_invoice_no"),
                        rs.getObject("settled_at", OffsetDateTime.class),
                        rs.getLong("dept_id")),
                args.toArray());
    }
}
