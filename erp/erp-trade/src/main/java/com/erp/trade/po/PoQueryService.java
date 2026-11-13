package com.erp.trade.po;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.LocalDate;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Map;
import java.util.NoSuchElementException;

@Service
public class PoQueryService {

    private static final DateTimeFormatter DAY = DateTimeFormatter.BASIC_ISO_DATE;

    private final JdbcTemplate jdbc;

    public PoQueryService(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    public record PoRow(long id, String poNo, String supplierCode, String supplierName,
                        LocalDate orderDate, LocalDate expectedDate, String status,
                        int lineCount, BigDecimal totalQty, BigDecimal receivedQty,
                        BigDecimal totalAmount, boolean createdByAgent) {
    }

    public record PoLineRow(long id, int lineNo, String materialCode, String materialName,
                            String spec, String unit, BigDecimal qty, BigDecimal receivedQty,
                            BigDecimal openQty, BigDecimal unitPrice, BigDecimal amount) {
    }

    public record ReceiptRef(long id, String grnNo, LocalDate receiptDate,
                             String warehouseName, String status, BigDecimal receivedQty) {
    }

    public record PoDetail(PoRow head, List<PoLineRow> lines, List<ReceiptRef> receipts) {
    }

    public record CreatePoLine(long materialId, BigDecimal qty, BigDecimal unitPrice) {
    }

    public record CreatePoRequest(long supplierId, LocalDate orderDate, LocalDate expectedDate,
                                  List<CreatePoLine> lines) {
    }

    public record Page<T>(List<T> items, long total) {
    }

    public record Filter(String sql, List<Object> args) {
    }

    private static final String HEAD_SELECT = """
            SELECT o.id, o.po_no, s.code AS supplier_code, s.name AS supplier_name,
                   o.order_date, o.expected_date, o.status, o.total_amount, o.created_by_agent,
                   (SELECT count(*) FROM erp.po_line l WHERE l.po_id = o.id) AS line_count,
                   (SELECT coalesce(sum(l.qty), 0) FROM erp.po_line l
                     WHERE l.po_id = o.id) AS total_qty,
                   (SELECT coalesce(sum(l.received_qty), 0) FROM erp.po_line l
                     WHERE l.po_id = o.id) AS received_qty
            FROM erp.po_order o
            JOIN erp.md_supplier s ON s.id = o.supplier_id
            """;

    private static final RowMapper<PoRow> HEAD_MAPPER = (rs, i) -> new PoRow(
            rs.getLong("id"),
            rs.getString("po_no"),
            rs.getString("supplier_code"),
            rs.getString("supplier_name"),
            rs.getObject("order_date", LocalDate.class),
            rs.getObject("expected_date", LocalDate.class),
            rs.getString("status"),
            rs.getInt("line_count"),
            rs.getBigDecimal("total_qty"),
            rs.getBigDecimal("received_qty"),
            rs.getBigDecimal("total_amount"),
            rs.getBoolean("created_by_agent"));

    public Page<PoRow> list(String status, String keyword, String supplierCode,
                            int limit, int offset, List<Long> deptIds) {
        if (deptIds != null && deptIds.isEmpty()) {
            return new Page<>(List.of(), 0);
        }
        int safeLimit = Math.max(1, Math.min(limit, 200));
        int safeOffset = Math.max(0, offset);

        Filter filter = buildFilter(status, keyword, supplierCode, deptIds);
        Long total = jdbc.queryForObject(
                "SELECT count(*) FROM erp.po_order o "
                        + "JOIN erp.md_supplier s ON s.id = o.supplier_id" + filter.sql(),
                Long.class, filter.args().toArray());

        List<Object> pageArgs = new ArrayList<>(filter.args());
        pageArgs.add(safeLimit);
        pageArgs.add(safeOffset);
        List<PoRow> items = jdbc.query(
                HEAD_SELECT + filter.sql()
                        + " ORDER BY o.order_date DESC, o.id DESC LIMIT ? OFFSET ?",
                HEAD_MAPPER, pageArgs.toArray());
        return new Page<>(items, total == null ? 0 : total);
    }

    public static Filter buildFilter(String status, String keyword, String supplierCode,
                                     List<Long> deptIds) {
        StringBuilder sql = new StringBuilder(" WHERE 1 = 1");
        List<Object> args = new ArrayList<>();
        if (status != null && !status.isBlank()) {
            sql.append(" AND o.status = ?");
            args.add(status);
        }
        if (keyword != null && !keyword.isBlank()) {
            sql.append(" AND (o.po_no ILIKE ? OR s.name ILIKE ?)");
            String like = "%" + keyword.trim() + "%";
            args.add(like);
            args.add(like);
        }
        if (supplierCode != null && !supplierCode.isBlank()) {
            sql.append(" AND s.code = ?");
            args.add(supplierCode);
        }
        if (deptIds != null) {
            sql.append(" AND o.dept_id IN (")
                    .append(String.join(",", Collections.nCopies(deptIds.size(), "?")))
                    .append(")");
            args.addAll(deptIds);
        }
        return new Filter(sql.toString(), args);
    }

    @Transactional
    public PoDetail create(CreatePoRequest request, long userId, Long deptId) {
        if (request == null || request.lines() == null || request.lines().isEmpty()) {
            throw new IllegalArgumentException("至少需要一行采购明细");
        }
        if (request.orderDate() == null) {
            throw new IllegalArgumentException("下单日期不能为空");
        }
        if (request.supplierId() <= 0) {
            throw new IllegalArgumentException("请选择供应商");
        }

        List<Map<String, Object>> suppliers = jdbc.queryForList(
                "SELECT code, name FROM erp.md_supplier "
                        + "WHERE id = ? AND status = 'ACTIVE'", request.supplierId());
        if (suppliers.isEmpty()) {
            throw new IllegalArgumentException("供应商不存在或已停用");
        }
        String supplierCode = String.valueOf(suppliers.get(0).get("code"));
        String supplierName = String.valueOf(suppliers.get(0).get("name"));

        List<PoLineRow> computed = new ArrayList<>();
        BigDecimal total = BigDecimal.ZERO;
        for (int i = 0; i < request.lines().size(); i++) {
            CreatePoLine line = request.lines().get(i);
            int lineNo = i + 1;
            if (line == null || line.materialId() <= 0) {
                throw new IllegalArgumentException("第 " + lineNo + " 行未选择物料");
            }
            if (line.qty() == null || line.qty().compareTo(BigDecimal.ZERO) <= 0) {
                throw new IllegalArgumentException("第 " + lineNo + " 行数量必须大于 0");
            }
            if (line.unitPrice() == null || line.unitPrice().compareTo(BigDecimal.ZERO) < 0) {
                throw new IllegalArgumentException("第 " + lineNo + " 行单价不能为负");
            }
            List<Map<String, Object>> materials = jdbc.queryForList(
                    "SELECT code, name, spec, unit FROM erp.md_material "
                            + "WHERE id = ? AND status = 'ACTIVE'", line.materialId());
            if (materials.isEmpty()) {
                throw new IllegalArgumentException("第 " + lineNo + " 行物料不存在或已停用");
            }
            Map<String, Object> material = materials.get(0);
            BigDecimal amount = line.qty().multiply(line.unitPrice())
                    .setScale(2, RoundingMode.HALF_UP);
            total = total.add(amount);
            computed.add(new PoLineRow(0L, lineNo,
                    String.valueOf(material.get("code")),
                    String.valueOf(material.get("name")),
                    material.get("spec") == null ? null : String.valueOf(material.get("spec")),
                    String.valueOf(material.get("unit")),
                    line.qty(), BigDecimal.ZERO, line.qty(), line.unitPrice(), amount));
        }

        Long id = jdbc.queryForObject("SELECT nextval('erp.po_order_id_seq')", Long.class);
        long poId = id == null ? 0L : id;
        String poNo = "PO-" + request.orderDate().format(DAY) + "-" + poId;
        jdbc.update("""
                INSERT INTO erp.po_order
                  (id, po_no, supplier_id, order_date, expected_date, status, total_amount,
                   dept_id, created_by, created_by_agent)
                VALUES (?, ?, ?, ?, ?, 'DRAFT', ?, ?, ?, false)
                """, poId, poNo, request.supplierId(), request.orderDate(),
                request.expectedDate(), total, deptId, userId);

        for (PoLineRow row : computed) {
            jdbc.update("""
                    INSERT INTO erp.po_line
                      (po_id, line_no, material_id, qty, received_qty, unit_price, amount)
                    VALUES (?, ?, ?, ?, 0, ?, ?)
                    """, poId, row.lineNo(),
                    request.lines().get(row.lineNo() - 1).materialId(),
                    row.qty(), row.unitPrice(), row.amount());
        }

        PoRow head = new PoRow(poId, poNo, supplierCode, supplierName, request.orderDate(),
                request.expectedDate(), "DRAFT", computed.size(),
                computed.stream().map(PoLineRow::qty).reduce(BigDecimal.ZERO, BigDecimal::add),
                BigDecimal.ZERO, total, false);
        return new PoDetail(head, computed, List.of());
    }

    public PoDetail detail(long id, List<Long> deptIds) {
        if (deptIds != null && deptIds.isEmpty()) {
            throw new NoSuchElementException("采购单不存在");
        }
        Filter filter = buildFilter(null, null, null, deptIds);
        List<Object> args = new ArrayList<>();
        args.add(id);
        args.addAll(filter.args());
        List<PoRow> heads = jdbc.query(
                HEAD_SELECT + " WHERE o.id = ?" + filter.sql().replace(" WHERE 1 = 1", ""),
                HEAD_MAPPER, args.toArray());
        if (heads.isEmpty()) {
            throw new NoSuchElementException("采购单不存在");
        }
        return new PoDetail(heads.get(0), lines(id), receipts(id));
    }

    private List<PoLineRow> lines(long poId) {
        return jdbc.query("""
                SELECT l.id, l.line_no, m.code AS material_code, m.name AS material_name,
                       m.spec, m.unit, l.qty, l.received_qty,
                       (l.qty - l.received_qty) AS open_qty, l.unit_price, l.amount
                FROM erp.po_line l
                JOIN erp.md_material m ON m.id = l.material_id
                WHERE l.po_id = ?
                ORDER BY l.line_no
                """, (rs, i) -> new PoLineRow(
                rs.getLong("id"),
                rs.getInt("line_no"),
                rs.getString("material_code"),
                rs.getString("material_name"),
                rs.getString("spec"),
                rs.getString("unit"),
                rs.getBigDecimal("qty"),
                rs.getBigDecimal("received_qty"),
                rs.getBigDecimal("open_qty"),
                rs.getBigDecimal("unit_price"),
                rs.getBigDecimal("amount")), poId);
    }

    private List<ReceiptRef> receipts(long poId) {
        return jdbc.query("""
                SELECT r.id, r.grn_no, r.receipt_date, w.name AS warehouse_name, r.status,
                       coalesce((SELECT sum(gl.qty) FROM erp.grn_line gl
                                  WHERE gl.grn_id = r.id), 0) AS received_qty
                FROM erp.grn_receipt r
                JOIN erp.md_warehouse w ON w.id = r.warehouse_id
                WHERE r.po_id = ?
                ORDER BY r.receipt_date DESC, r.id DESC
                """, (rs, i) -> new ReceiptRef(
                rs.getLong("id"),
                rs.getString("grn_no"),
                rs.getObject("receipt_date", LocalDate.class),
                rs.getString("warehouse_name"),
                rs.getString("status"),
                rs.getBigDecimal("received_qty")), poId);
    }
}
