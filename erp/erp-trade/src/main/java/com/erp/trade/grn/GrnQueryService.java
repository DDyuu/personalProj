package com.erp.trade.grn;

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
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.NoSuchElementException;

@Service
public class GrnQueryService {

    private static final DateTimeFormatter DAY = DateTimeFormatter.BASIC_ISO_DATE;

    private final JdbcTemplate jdbc;

    public GrnQueryService(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    public record GrnRow(long id, String grnNo, String poNo, String supplierName,
                         LocalDate receiptDate, String warehouseName, String status,
                         BigDecimal receivedQty, BigDecimal receivedAmount,
                         boolean createdByAgent) {
    }

    public record GrnLineRow(long id, long poLineId, String materialCode, String materialName,
                             String unit, BigDecimal qty, String batchNo,
                             BigDecimal unitPrice, BigDecimal amount) {
    }

    public record GrnDetail(GrnRow head, List<GrnLineRow> lines) {
    }

    public record Page<T>(List<T> items, long total) {
    }

    public record Filter(String sql, List<Object> args) {
    }

    public record CreateGrnLine(long poLineId, BigDecimal qty, String batchNo) {
    }

    public record CreateGrnRequest(LocalDate receiptDate, long warehouseId,
                                   List<CreateGrnLine> lines) {
    }

    private static final String HEAD_SELECT = """
            SELECT r.id, r.grn_no, o.po_no, s.name AS supplier_name, r.receipt_date,
                   w.name AS warehouse_name, r.status, r.created_by_agent,
                   coalesce((SELECT sum(gl.qty) FROM erp.grn_line gl
                              WHERE gl.grn_id = r.id), 0) AS received_qty,
                   coalesce((SELECT sum(gl.qty * gl.unit_price) FROM erp.grn_line gl
                              WHERE gl.grn_id = r.id), 0) AS received_amount
            FROM erp.grn_receipt r
            JOIN erp.po_order o ON o.id = r.po_id
            JOIN erp.md_supplier s ON s.id = o.supplier_id
            JOIN erp.md_warehouse w ON w.id = r.warehouse_id
            """;

    private static final RowMapper<GrnRow> HEAD_MAPPER = (rs, i) -> new GrnRow(
            rs.getLong("id"),
            rs.getString("grn_no"),
            rs.getString("po_no"),
            rs.getString("supplier_name"),
            rs.getObject("receipt_date", LocalDate.class),
            rs.getString("warehouse_name"),
            rs.getString("status"),
            rs.getBigDecimal("received_qty"),
            rs.getBigDecimal("received_amount"),
            rs.getBoolean("created_by_agent"));

    public Page<GrnRow> list(String status, String keyword, int limit, int offset,
                             List<Long> deptIds) {
        if (deptIds != null && deptIds.isEmpty()) {
            return new Page<>(List.of(), 0);
        }
        int safeLimit = Math.max(1, Math.min(limit, 200));
        int safeOffset = Math.max(0, offset);
        Filter filter = buildFilter(status, keyword, deptIds);

        Long total = jdbc.queryForObject(
                "SELECT count(*) FROM erp.grn_receipt r "
                        + "JOIN erp.po_order o ON o.id = r.po_id "
                        + "JOIN erp.md_supplier s ON s.id = o.supplier_id" + filter.sql(),
                Long.class, filter.args().toArray());

        List<Object> pageArgs = new ArrayList<>(filter.args());
        pageArgs.add(safeLimit);
        pageArgs.add(safeOffset);
        List<GrnRow> items = jdbc.query(
                HEAD_SELECT + filter.sql()
                        + " ORDER BY r.receipt_date DESC, r.id DESC LIMIT ? OFFSET ?",
                HEAD_MAPPER, pageArgs.toArray());
        return new Page<>(items, total == null ? 0 : total);
    }

    public static Filter buildFilter(String status, String keyword, List<Long> deptIds) {
        StringBuilder sql = new StringBuilder(" WHERE 1 = 1");
        List<Object> args = new ArrayList<>();
        if (status != null && !status.isBlank()) {
            sql.append(" AND r.status = ?");
            args.add(status);
        }
        if (keyword != null && !keyword.isBlank()) {
            sql.append(" AND (r.grn_no ILIKE ? OR o.po_no ILIKE ? OR s.name ILIKE ?)");
            String like = "%" + keyword.trim() + "%";
            args.add(like);
            args.add(like);
            args.add(like);
        }
        if (deptIds != null) {
            sql.append(" AND r.dept_id IN (")
                    .append(String.join(",", Collections.nCopies(deptIds.size(), "?")))
                    .append(")");
            args.addAll(deptIds);
        }
        return new Filter(sql.toString(), args);
    }

    @Transactional
    public GrnDetail createFromPo(long poId, CreateGrnRequest request, long userId,
                                  List<Long> deptIds) {
        if (request == null || request.receiptDate() == null) {
            throw new IllegalArgumentException("收货日期不能为空");
        }
        if (request.lines() == null || request.lines().isEmpty()) {
            throw new IllegalArgumentException("至少需要一行收货明细");
        }
        if (deptIds != null && deptIds.isEmpty()) {
            throw new NoSuchElementException("采购单不存在");
        }
        StringBuilder headSql = new StringBuilder(
                "SELECT po_no, status, dept_id FROM erp.po_order WHERE id = ?");
        List<Object> headArgs = new ArrayList<>();
        headArgs.add(poId);
        if (deptIds != null) {
            headSql.append(" AND dept_id IN (")
                    .append(String.join(",", Collections.nCopies(deptIds.size(), "?")))
                    .append(")");
            headArgs.addAll(deptIds);
        }
        List<Map<String, Object>> heads = jdbc.queryForList(
                headSql.toString(), headArgs.toArray());
        if (heads.isEmpty()) {
            throw new NoSuchElementException("采购单不存在");
        }
        Map<String, Object> po = heads.get(0);
        if (!"APPROVED".equals(po.get("status"))) {
            throw new IllegalStateException("采购单未审批，不能生成收货单");
        }
        if (jdbc.queryForList("SELECT id FROM erp.md_warehouse "
                + "WHERE id = ? AND status = 'ACTIVE'", request.warehouseId()).isEmpty()) {
            throw new IllegalArgumentException("仓库不存在或已停用");
        }

        List<DraftLine> drafts = new ArrayList<>();
        Map<Long, BigDecimal> requested = new HashMap<>();
        for (int i = 0; i < request.lines().size(); i++) {
            CreateGrnLine line = request.lines().get(i);
            int lineNo = i + 1;
            if (line == null || line.poLineId() <= 0) {
                throw new IllegalArgumentException("第 " + lineNo + " 行未选择采购行");
            }
            List<Map<String, Object>> poLines = jdbc.queryForList(
                    "SELECT id, material_id, unit_price, qty, received_qty "
                            + "FROM erp.po_line WHERE id = ? AND po_id = ? FOR UPDATE",
                    line.poLineId(), poId);
            if (poLines.isEmpty()) {
                throw new IllegalArgumentException("第 " + lineNo + " 行不属于该采购单");
            }
            Map<String, Object> poLine = poLines.get(0);
            BigDecimal openQty = ((BigDecimal) poLine.get("qty"))
                    .subtract(poLine.get("received_qty") == null
                            ? BigDecimal.ZERO : (BigDecimal) poLine.get("received_qty"));
            if (line.qty() == null || line.qty().compareTo(BigDecimal.ZERO) <= 0) {
                throw new IllegalArgumentException("第 " + lineNo + " 行数量必须大于 0");
            }
            BigDecimal accumulated = requested.getOrDefault(line.poLineId(), BigDecimal.ZERO)
                    .add(line.qty());
            if (accumulated.compareTo(openQty) > 0) {
                throw new IllegalArgumentException("第 " + lineNo + " 行数量超过可收数量（可收 "
                        + openQty.stripTrailingZeros().toPlainString() + "）");
            }
            requested.put(line.poLineId(), accumulated);
            BigDecimal unitPrice = (BigDecimal) poLine.get("unit_price");
            drafts.add(new DraftLine(line.poLineId(),
                    ((Number) poLine.get("material_id")).longValue(),
                    line.qty(), line.batchNo(), unitPrice,
                    line.qty().multiply(unitPrice).setScale(2, RoundingMode.HALF_UP)));
        }

        Long sequence = jdbc.queryForObject("SELECT nextval('erp.grn_receipt_id_seq')", Long.class);
        long grnId = sequence == null ? 0L : sequence;
        String grnNo = "GRN-" + request.receiptDate().format(DAY) + "-" + grnId;
        jdbc.update("""
                INSERT INTO erp.grn_receipt
                  (id, grn_no, po_id, receipt_date, warehouse_id, status, dept_id,
                   created_by, created_by_agent)
                VALUES (?, ?, ?, ?, ?, 'DRAFT', ?, ?, false)
                """, grnId, grnNo, poId, request.receiptDate(), request.warehouseId(),
                po.get("dept_id"), userId);

        List<GrnLineRow> computed = new ArrayList<>();
        for (DraftLine draft : drafts) {
            String batchNo = draft.batchNo() == null || draft.batchNo().isBlank()
                    ? "B-" + grnNo + "-" + draft.poLineId() : draft.batchNo();
            jdbc.update("""
                    INSERT INTO erp.grn_line
                      (grn_id, po_line_id, material_id, qty, batch_no, unit_price)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """, grnId, draft.poLineId(), draft.materialId(), draft.qty(),
                    batchNo, draft.unitPrice());
            computed.add(new GrnLineRow(0L, draft.poLineId(), null, null, null,
                    draft.qty(), batchNo, draft.unitPrice(), draft.amount()));
        }
        // 收货数量只在过账时累加，这里不更新 po_line.received_qty。
        GrnRow head = new GrnRow(grnId, grnNo, String.valueOf(po.get("po_no")), null,
                request.receiptDate(), null, "DRAFT", BigDecimal.ZERO, BigDecimal.ZERO, false);
        return new GrnDetail(head, computed);
    }

    private record DraftLine(long poLineId, long materialId, BigDecimal qty, String batchNo,
                             BigDecimal unitPrice, BigDecimal amount) {
    }

    public GrnDetail detail(long id, List<Long> deptIds) {
        if (deptIds != null && deptIds.isEmpty()) {
            throw new NoSuchElementException("收货单不存在");
        }
        Filter filter = buildFilter(null, null, deptIds);
        List<Object> args = new ArrayList<>();
        args.add(id);
        args.addAll(filter.args());
        List<GrnRow> heads = jdbc.query(
                HEAD_SELECT + " WHERE r.id = ?" + filter.sql().replace(" WHERE 1 = 1", ""),
                HEAD_MAPPER, args.toArray());
        if (heads.isEmpty()) {
            throw new NoSuchElementException("收货单不存在");
        }
        return new GrnDetail(heads.get(0), lines(id));
    }

    private List<GrnLineRow> lines(long grnId) {
        return jdbc.query("""
                SELECT gl.id, gl.po_line_id, m.code AS material_code, m.name AS material_name,
                       m.unit, gl.qty, gl.batch_no, gl.unit_price,
                       round(gl.qty * gl.unit_price, 2) AS amount
                FROM erp.grn_line gl
                JOIN erp.md_material m ON m.id = gl.material_id
                WHERE gl.grn_id = ?
                ORDER BY gl.id
                """, (rs, i) -> new GrnLineRow(
                rs.getLong("id"),
                rs.getLong("po_line_id"),
                rs.getString("material_code"),
                rs.getString("material_name"),
                rs.getString("unit"),
                rs.getBigDecimal("qty"),
                rs.getString("batch_no"),
                rs.getBigDecimal("unit_price"),
                rs.getBigDecimal("amount")), grnId);
    }
}
