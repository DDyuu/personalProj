package com.erp.admin.biz;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

@Service
public class BizWorkbenchService {

    private final JdbcTemplate jdbc;

    public BizWorkbenchService(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    public record Kpi(int pendingPoCount, int openPoCount, int draftGrnCount,
                      BigDecimal stockAmount, int pendingInvoiceCount,
                      int exceptionInvoiceCount) {
    }

    public record OverdueOrder(long id, String poNo, String supplierName, LocalDate expectedDate,
                               BigDecimal openQty, int overdueDays) {
    }

    public record RiskyInvoice(long id, String invoiceNo, String supplierName, String status,
                               BigDecimal amountTotal) {
    }

    public record Workbench(Kpi kpi, List<OverdueOrder> overdueOrders,
                            List<RiskyInvoice> riskyInvoices) {
    }

    /** 采购单与收货单的部门谓词；deptIds 为 null 表示全部数据。 */
    private static String deptClause(String column, List<Long> deptIds) {
        if (deptIds == null) return "";
        return " AND " + column + " IN ("
                + String.join(",", Collections.nCopies(deptIds.size(), "?")) + ")";
    }

    public Workbench load(List<Long> deptIds) {
        if (deptIds != null && deptIds.isEmpty()) {
            return new Workbench(new Kpi(0, 0, 0, BigDecimal.ZERO, 0, 0),
                    List.of(), List.of());
        }
        Object[] args = deptIds == null ? new Object[0] : deptIds.toArray();

        int pendingPo = count("SELECT count(*) FROM erp.po_order o WHERE o.status = 'DRAFT'"
                + deptClause("o.dept_id", deptIds), args);
        int openPo = count("""
                SELECT count(*) FROM erp.po_order o
                WHERE o.status = 'APPROVED'
                  AND EXISTS (SELECT 1 FROM erp.po_line l
                               WHERE l.po_id = o.id AND l.qty > l.received_qty)
                """ + deptClause("o.dept_id", deptIds), args);
        int draftGrn = count("SELECT count(*) FROM erp.grn_receipt r WHERE r.status = 'DRAFT'"
                + deptClause("r.dept_id", deptIds), args);
        BigDecimal stockAmount = jdbc.queryForObject("""
                SELECT coalesce(round(sum(b.qty_on_hand * b.unit_cost), 2), 0)
                FROM erp.st_batch b
                JOIN erp.md_warehouse w ON w.id = b.warehouse_id
                WHERE b.qty_on_hand > 0
                """ + deptClause("w.dept_id", deptIds), BigDecimal.class, args);
        int pendingInvoice = count("""
                SELECT count(*) FROM erp.ap_invoice ai
                JOIN erp.po_order o ON o.id = ai.po_id
                WHERE ai.status IN ('VARIANCE', 'EXCEPTION') AND ai.approved_at IS NULL
                """ + deptClause("o.dept_id", deptIds), args);
        int exceptionInvoice = count("""
                SELECT count(*) FROM erp.ap_invoice ai
                JOIN erp.po_order o ON o.id = ai.po_id
                WHERE ai.status = 'EXCEPTION'
                """ + deptClause("o.dept_id", deptIds), args);

        List<Object> listArgs = new ArrayList<>();
        if (deptIds != null) listArgs.addAll(deptIds);
        listArgs.add(5);
        List<OverdueOrder> overdue = jdbc.query("""
                SELECT o.id, o.po_no, s.name AS supplier_name, o.expected_date,
                       coalesce((SELECT sum(l.qty - l.received_qty) FROM erp.po_line l
                                  WHERE l.po_id = o.id AND l.qty > l.received_qty), 0) AS open_qty,
                       (current_date - o.expected_date) AS overdue_days
                FROM erp.po_order o
                JOIN erp.md_supplier s ON s.id = o.supplier_id
                WHERE o.status = 'APPROVED' AND o.expected_date < current_date
                  AND EXISTS (SELECT 1 FROM erp.po_line l
                               WHERE l.po_id = o.id AND l.qty > l.received_qty)
                """ + deptClause("o.dept_id", deptIds)
                + " ORDER BY overdue_days DESC, o.id DESC LIMIT ?",
                (rs, i) -> new OverdueOrder(
                        rs.getLong("id"), rs.getString("po_no"), rs.getString("supplier_name"),
                        rs.getObject("expected_date", LocalDate.class),
                        rs.getBigDecimal("open_qty"), rs.getInt("overdue_days")),
                listArgs.toArray());

        List<Object> invoiceArgs = new ArrayList<>();
        if (deptIds != null) invoiceArgs.addAll(deptIds);
        invoiceArgs.add(5);
        List<RiskyInvoice> risky = jdbc.query("""
                SELECT ai.id, ai.invoice_no, s.name AS supplier_name, ai.status, ai.amount_total
                FROM erp.ap_invoice ai
                JOIN erp.po_order o ON o.id = ai.po_id
                JOIN erp.md_supplier s ON s.id = ai.supplier_id
                WHERE ai.status IN ('VARIANCE', 'EXCEPTION')
                """ + deptClause("o.dept_id", deptIds)
                + " ORDER BY ai.amount_total DESC, ai.id DESC LIMIT ?",
                (rs, i) -> new RiskyInvoice(
                        rs.getLong("id"), rs.getString("invoice_no"),
                        rs.getString("supplier_name"), rs.getString("status"),
                        rs.getBigDecimal("amount_total")),
                invoiceArgs.toArray());

        return new Workbench(new Kpi(pendingPo, openPo, draftGrn,
                stockAmount == null ? BigDecimal.ZERO : stockAmount,
                pendingInvoice, exceptionInvoice), overdue, risky);
    }

    private int count(String sql, Object[] args) {
        Integer value = jdbc.queryForObject(sql, Integer.class, args);
        return value == null ? 0 : value;
    }
}
