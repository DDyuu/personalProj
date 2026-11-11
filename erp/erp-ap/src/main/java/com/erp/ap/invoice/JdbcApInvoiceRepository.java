package com.erp.ap.invoice;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.stereotype.Repository;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.List;
import java.util.Optional;
import java.util.stream.Collectors;

@Repository
public class JdbcApInvoiceRepository implements ApInvoiceRepository {

    private static final RowMapper<InvoiceHead> HEAD_MAPPER = (rs, i) -> new InvoiceHead(
            rs.getLong("id"),
            rs.getString("invoice_no"),
            rs.getLong("supplier_id"),
            rs.getString("supplier_name"),
            rs.getLong("po_id"),
            rs.getString("po_no"),
            rs.getObject("invoice_date", LocalDate.class),
            rs.getBigDecimal("amount_excl_tax"),
            rs.getBigDecimal("tax_amount"),
            rs.getBigDecimal("amount_total"),
            rs.getString("status"),
            rs.getString("match_note"),
            rs.getObject("approved_by") == null ? null : rs.getLong("approved_by"),
            rs.getObject("approved_at", OffsetDateTime.class),
            rs.getLong("dept_id"),
            rs.getObject("created_at", OffsetDateTime.class),
            rs.getInt("matched_count"),
            rs.getInt("variance_count"),
            rs.getInt("exception_count"));

    private static final String HEAD_SELECT = """
            SELECT ai.id, ai.invoice_no, ai.supplier_id, s.name AS supplier_name,
                   ai.po_id, o.po_no, ai.invoice_date, ai.amount_excl_tax, ai.tax_amount,
                   ai.amount_total, ai.status, ai.match_note, ai.approved_by, ai.approved_at,
                   o.dept_id, ai.created_at,
                   (SELECT count(*) FROM erp.ap_match m
                     WHERE m.invoice_id = ai.id AND m.status = 'MATCHED') AS matched_count,
                   (SELECT count(*) FROM erp.ap_match m
                     WHERE m.invoice_id = ai.id AND m.status = 'PRICE_VARIANCE') AS variance_count,
                   (SELECT count(*) FROM erp.ap_match m
                     WHERE m.invoice_id = ai.id
                       AND m.status IN ('QTY_OVER','NO_RECEIPT','NO_PO_LINE')) AS exception_count
            FROM erp.ap_invoice ai
            JOIN erp.md_supplier s ON s.id = ai.supplier_id
            JOIN erp.po_order o ON o.id = ai.po_id
            """;

    private final JdbcTemplate jdbc;

    public JdbcApInvoiceRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    @Override
    public Optional<PoSnapshot> findPo(long poId) {
        return queryPo(poId, false);
    }

    @Override
    public Optional<PoSnapshot> lockPo(long poId) {
        return queryPo(poId, true);
    }

    private Optional<PoSnapshot> queryPo(long poId, boolean lock) {
        List<PoSnapshot> rows = jdbc.query(
                "SELECT id, po_no, supplier_id, status, dept_id FROM erp.po_order WHERE id = ?"
                        + (lock ? " FOR UPDATE" : ""),
                (rs, i) -> new PoSnapshot(rs.getLong("id"), rs.getString("po_no"),
                        rs.getLong("supplier_id"), rs.getString("status"), rs.getLong("dept_id")),
                poId);
        return rows.stream().findFirst();
    }

    @Override
    public Optional<PoLineSnapshot> lockPoLine(long poLineId, long poId) {
        List<PoLineSnapshot> rows = jdbc.query(
                "SELECT id, po_id, material_id, qty, received_qty, unit_price "
                        + "FROM erp.po_line WHERE id = ? AND po_id = ? FOR UPDATE",
                (rs, i) -> mapPoLine(rs), poLineId, poId);
        return rows.stream().findFirst();
    }

    @Override
    public List<PoLineSnapshot> lockPoLinesByMaterial(long poId, long materialId) {
        return jdbc.query(
                "SELECT id, po_id, material_id, qty, received_qty, unit_price "
                        + "FROM erp.po_line WHERE po_id = ? AND material_id = ? ORDER BY id FOR UPDATE",
                (rs, i) -> mapPoLine(rs), poId, materialId);
    }

    private static PoLineSnapshot mapPoLine(java.sql.ResultSet rs) throws java.sql.SQLException {
        return new PoLineSnapshot(
                rs.getLong("id"),
                rs.getLong("po_id"),
                rs.getLong("material_id"),
                rs.getBigDecimal("qty"),
                rs.getBigDecimal("received_qty"),
                rs.getBigDecimal("unit_price"));
    }

    @Override
    public BigDecimal sumInvoicedQty(long poLineId, long excludeInvoiceId) {
        BigDecimal sum = jdbc.queryForObject(
                "SELECT coalesce(sum(al.qty), 0) FROM erp.ap_invoice_line al "
                        + "WHERE al.po_line_id = ? AND al.invoice_id <> ?",
                BigDecimal.class, poLineId, excludeInvoiceId);
        return sum == null ? BigDecimal.ZERO : sum;
    }

    @Override
    public boolean existsInvoice(long supplierId, String invoiceNo) {
        Integer count = jdbc.queryForObject(
                "SELECT count(*) FROM erp.ap_invoice WHERE supplier_id = ? AND invoice_no = ?",
                Integer.class, supplierId, invoiceNo);
        return count != null && count > 0;
    }

    @Override
    public long insertInvoice(InvoiceDraft draft) {
        jdbc.update("INSERT INTO erp.ap_invoice "
                        + "(invoice_no, supplier_id, po_id, invoice_date, amount_excl_tax, "
                        + "tax_amount, amount_total, status, created_by) "
                        + "VALUES (?, ?, ?, ?, ?, ?, ?, 'REGISTERED', ?)",
                draft.invoiceNo(), draft.supplierId(), draft.poId(), draft.invoiceDate(),
                draft.amountExclTax(), draft.taxAmount(), draft.amountTotal(), draft.createdBy());
        Long id = jdbc.queryForObject(
                "SELECT id FROM erp.ap_invoice WHERE supplier_id = ? AND invoice_no = ?",
                Long.class, draft.supplierId(), draft.invoiceNo());
        if (id == null) {
            throw new IllegalStateException("发票写入后未找到: " + draft.invoiceNo());
        }
        return id;
    }

    @Override
    public long insertInvoiceLine(long invoiceId, LineDraft line) {
        jdbc.update("INSERT INTO erp.ap_invoice_line "
                        + "(invoice_id, line_no, material_id, po_line_id, qty, unit_price, amount) "
                        + "VALUES (?, ?, ?, ?, ?, ?, ?)",
                invoiceId, line.lineNo(), line.materialId(), line.poLineId(),
                line.qty(), line.unitPrice(), line.amount());
        Long id = jdbc.queryForObject(
                "SELECT id FROM erp.ap_invoice_line WHERE invoice_id = ? AND line_no = ?",
                Long.class, invoiceId, line.lineNo());
        if (id == null) {
            throw new IllegalStateException("发票行写入后未找到: " + invoiceId + "/" + line.lineNo());
        }
        return id;
    }

    @Override
    public void insertMatch(MatchDraft draft) {
        jdbc.update("INSERT INTO erp.ap_match "
                        + "(invoice_id, invoice_line_id, po_line_id, po_qty, received_qty, "
                        + "invoiced_qty_prev, invoice_qty, po_price, invoice_price, qty_diff, "
                        + "price_diff_pct, amount_diff, status, reasons) "
                        + "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CAST(? AS jsonb))",
                draft.invoiceId(), draft.invoiceLineId(), draft.poLineId(), draft.poQty(),
                draft.receivedQty(),
                draft.invoicedQtyPrev(), draft.invoiceQty(), draft.poPrice(), draft.invoicePrice(),
                draft.qtyDiff(), draft.priceDiffPct(), draft.amountDiff(), draft.status(),
                draft.reasonsJson());
    }

    @Override
    public void updateInvoiceStatus(long invoiceId, String status) {
        jdbc.update("UPDATE erp.ap_invoice SET status = ? WHERE id = ?", status, invoiceId);
    }

    @Override
    public Optional<InvoiceHead> findHead(long invoiceId) {
        List<InvoiceHead> rows = jdbc.query(HEAD_SELECT + " WHERE ai.id = ?", HEAD_MAPPER, invoiceId);
        return rows.stream().findFirst();
    }

    @Override
    public Optional<InvoiceHead> lockHead(long invoiceId) {
        List<InvoiceHead> rows = jdbc.query(HEAD_SELECT + " WHERE ai.id = ? FOR UPDATE OF ai",
                HEAD_MAPPER, invoiceId);
        return rows.stream().findFirst();
    }

    @Override
    public List<InvoiceHead> listHeads(String status, int limit, List<Long> deptIds) {
        if (deptIds != null && deptIds.isEmpty()) {
            return List.of();
        }
        int safeLimit = Math.max(1, Math.min(limit, 200));
        StringBuilder sql = new StringBuilder(HEAD_SELECT);
        List<Object> args = new ArrayList<>();
        sql.append(" WHERE 1 = 1");
        if (status != null && !status.isBlank()) {
            sql.append(" AND ai.status = ?");
            args.add(status);
        }
        if (deptIds != null) {
            sql.append(" AND o.dept_id IN (")
                    .append(deptIds.stream().map(x -> "?").collect(Collectors.joining(",")))
                    .append(")");
            args.addAll(deptIds);
        }
        sql.append(" ORDER BY ai.id DESC LIMIT ?");
        args.add(safeLimit);
        return jdbc.query(sql.toString(), HEAD_MAPPER, args.toArray());
    }

    @Override
    public List<InvoiceLineView> findLineViews(long invoiceId) {
        return jdbc.query("""
                SELECT al.id, al.line_no, al.material_id, m.code AS material_code,
                       m.name AS material_name, al.po_line_id, al.qty, al.unit_price, al.amount,
                       am.po_qty, am.received_qty, am.invoiced_qty_prev,
                       (coalesce(am.received_qty, 0) - coalesce(am.invoiced_qty_prev, 0)) AS open_qty,
                       am.po_price, am.qty_diff, am.price_diff_pct, am.amount_diff,
                       coalesce(am.status, 'NO_PO_LINE') AS match_status,
                       coalesce(am.reasons -> 0 ->> 'message', '') AS match_reason
                FROM erp.ap_invoice_line al
                JOIN erp.md_material m ON m.id = al.material_id
                LEFT JOIN erp.ap_match am ON am.invoice_line_id = al.id
                WHERE al.invoice_id = ?
                ORDER BY al.line_no
                """,
                (rs, i) -> new InvoiceLineView(
                        rs.getLong("id"),
                        rs.getInt("line_no"),
                        rs.getLong("material_id"),
                        rs.getString("material_code"),
                        rs.getString("material_name"),
                        rs.getObject("po_line_id") == null ? null : rs.getLong("po_line_id"),
                        rs.getBigDecimal("qty"),
                        rs.getBigDecimal("unit_price"),
                        rs.getBigDecimal("amount"),
                        rs.getBigDecimal("po_qty"),
                        rs.getBigDecimal("received_qty"),
                        rs.getBigDecimal("invoiced_qty_prev"),
                        rs.getBigDecimal("open_qty"),
                        rs.getBigDecimal("po_price"),
                        rs.getBigDecimal("qty_diff"),
                        rs.getBigDecimal("price_diff_pct"),
                        rs.getBigDecimal("amount_diff"),
                        rs.getString("match_status"),
                        rs.getString("match_reason")),
                invoiceId);
    }

    @Override
    public void approve(long invoiceId, long userId, String note) {
        jdbc.update("UPDATE erp.ap_invoice SET status = 'APPROVED', approved_by = ?, "
                        + "approved_at = now(), match_note = ? WHERE id = ?",
                userId, note, invoiceId);
    }

    @Override
    public List<AccrualRow> findOpenAccruals(long poLineId, String period) {
        return jdbc.query("SELECT id, period, po_line_id, qty, unit_price, amount, status "
                        + "FROM erp.ap_accrual WHERE po_line_id = ? AND period <= ? AND status = 'OPEN' "
                        + "ORDER BY period FOR UPDATE",
                (rs, i) -> new AccrualRow(
                        rs.getLong("id"),
                        rs.getString("period"),
                        rs.getLong("po_line_id"),
                        rs.getBigDecimal("qty"),
                        rs.getBigDecimal("unit_price"),
                        rs.getBigDecimal("amount"),
                        rs.getString("status")),
                poLineId, period);
    }

    @Override
    public void settleAccruals(List<Long> accrualIds, long invoiceId) {
        if (accrualIds.isEmpty()) {
            return;
        }
        String placeholders = accrualIds.stream().map(x -> "?").collect(Collectors.joining(","));
        List<Object> args = new ArrayList<>();
        args.add(invoiceId);
        args.addAll(accrualIds);
        jdbc.update("UPDATE erp.ap_accrual SET status = 'SETTLED', invoice_id = ?, "
                + "settled_at = now(), updated_at = now() WHERE id IN (" + placeholders + ")", args.toArray());
    }
}
