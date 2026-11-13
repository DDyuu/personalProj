package com.erp.stock.query;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

@Service
public class StockQueryService {

    private final JdbcTemplate jdbc;

    public StockQueryService(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    public record BatchRow(long id, String materialCode, String materialName, String spec,
                           String unit, String warehouseCode, String warehouseName,
                           String batchNo, BigDecimal qtyOnHand, BigDecimal unitCost,
                           BigDecimal amount, LocalDate inDate, int ageDays,
                           LocalDate lastMoveDate) {
    }

    public record MovementRow(long id, OffsetDateTime occurredAt, String materialCode,
                              String materialName, String warehouseName, String moveType,
                              BigDecimal qty, BigDecimal unitCost, BigDecimal amount,
                              String refType, Long refId) {
    }

    public record WarehouseSummary(String warehouseCode, String warehouseName,
                                   BigDecimal qty, BigDecimal amount) {
    }

    public record StockSummary(int batchCount, int materialCount, BigDecimal totalQty,
                               BigDecimal totalAmount, int slowMovingCount,
                               List<WarehouseSummary> warehouses) {
    }

    public record Filter(String sql, List<Object> args) {
    }

    public static boolean isSlowMoving(int ageDays) {
        return ageDays >= 180;
    }

    public static Filter batchFilter(String keyword, String warehouseCode, List<Long> deptIds) {
        StringBuilder sql = new StringBuilder(" WHERE b.qty_on_hand > 0");
        List<Object> args = new ArrayList<>();
        if (keyword != null && !keyword.isBlank()) {
            sql.append(" AND (m.code ILIKE ? OR m.name ILIKE ?)");
            String like = "%" + keyword.trim() + "%";
            args.add(like);
            args.add(like);
        }
        if (warehouseCode != null && !warehouseCode.isBlank()) {
            sql.append(" AND w.code = ?");
            args.add(warehouseCode);
        }
        appendDept(sql, args, deptIds);
        return new Filter(sql.toString(), args);
    }

    private static void appendDept(StringBuilder sql, List<Object> args, List<Long> deptIds) {
        if (deptIds != null) {
            sql.append(" AND w.dept_id IN (")
                    .append(String.join(",", Collections.nCopies(deptIds.size(), "?")))
                    .append(")");
            args.addAll(deptIds);
        }
    }

    public List<BatchRow> batches(String keyword, String warehouseCode, int limit,
                                  List<Long> deptIds) {
        if (deptIds != null && deptIds.isEmpty()) {
            return List.of();
        }
        int safeLimit = Math.max(1, Math.min(limit, 300));
        Filter filter = batchFilter(keyword, warehouseCode, deptIds);
        List<Object> args = new ArrayList<>(filter.args());
        args.add(safeLimit);
        return jdbc.query("""
                SELECT b.id, m.code AS material_code, m.name AS material_name, m.spec, m.unit,
                       w.code AS warehouse_code, w.name AS warehouse_name, b.batch_no,
                       b.qty_on_hand, b.unit_cost, round(b.qty_on_hand * b.unit_cost, 2) AS amount,
                       b.in_date, (current_date - b.in_date) AS age_days, b.last_move_date
                FROM erp.st_batch b
                JOIN erp.md_material m ON m.id = b.material_id
                JOIN erp.md_warehouse w ON w.id = b.warehouse_id
                """ + filter.sql() + " ORDER BY amount DESC, b.id LIMIT ?",
                (rs, i) -> new BatchRow(
                        rs.getLong("id"),
                        rs.getString("material_code"),
                        rs.getString("material_name"),
                        rs.getString("spec"),
                        rs.getString("unit"),
                        rs.getString("warehouse_code"),
                        rs.getString("warehouse_name"),
                        rs.getString("batch_no"),
                        rs.getBigDecimal("qty_on_hand"),
                        rs.getBigDecimal("unit_cost"),
                        rs.getBigDecimal("amount"),
                        rs.getObject("in_date", LocalDate.class),
                        rs.getInt("age_days"),
                        rs.getObject("last_move_date", LocalDate.class)),
                args.toArray());
    }

    public List<MovementRow> movements(String keyword, String moveType, int limit,
                                       List<Long> deptIds) {
        if (deptIds != null && deptIds.isEmpty()) {
            return List.of();
        }
        int safeLimit = Math.max(1, Math.min(limit, 300));
        StringBuilder sql = new StringBuilder("""
                SELECT mv.id, mv.occurred_at, m.code AS material_code, m.name AS material_name,
                       w.name AS warehouse_name, mv.move_type, mv.qty, mv.unit_cost,
                       round(mv.qty * mv.unit_cost, 2) AS amount, mv.ref_type, mv.ref_id
                FROM erp.st_movement mv
                JOIN erp.md_material m ON m.id = mv.material_id
                LEFT JOIN erp.st_batch b ON b.id = mv.batch_id
                LEFT JOIN erp.md_warehouse w ON w.id = b.warehouse_id
                WHERE 1 = 1
                """);
        List<Object> args = new ArrayList<>();
        if (keyword != null && !keyword.isBlank()) {
            sql.append(" AND (m.code ILIKE ? OR m.name ILIKE ?)");
            String like = "%" + keyword.trim() + "%";
            args.add(like);
            args.add(like);
        }
        if (moveType != null && !moveType.isBlank()) {
            sql.append(" AND mv.move_type = ?");
            args.add(moveType);
        }
        appendDept(sql, args, deptIds);
        sql.append(" ORDER BY mv.occurred_at DESC, mv.id DESC LIMIT ?");
        args.add(safeLimit);

        return jdbc.query(sql.toString(), (rs, i) -> new MovementRow(
                rs.getLong("id"),
                rs.getObject("occurred_at", OffsetDateTime.class),
                rs.getString("material_code"),
                rs.getString("material_name"),
                rs.getString("warehouse_name"),
                rs.getString("move_type"),
                rs.getBigDecimal("qty"),
                rs.getBigDecimal("unit_cost"),
                rs.getBigDecimal("amount"),
                rs.getString("ref_type"),
                rs.getObject("ref_id") == null ? null : rs.getLong("ref_id")), args.toArray());
    }

    public StockSummary summary(List<Long> deptIds) {
        if (deptIds != null && deptIds.isEmpty()) {
            return new StockSummary(0, 0, BigDecimal.ZERO, BigDecimal.ZERO, 0, List.of());
        }
        StringBuilder where = new StringBuilder(" WHERE b.qty_on_hand > 0");
        List<Object> args = new ArrayList<>();
        appendDept(where, args, deptIds);
        Object[] argArray = args.toArray();

        List<WarehouseSummary> warehouses = jdbc.query("""
                SELECT w.code, w.name, coalesce(sum(b.qty_on_hand), 0) AS qty,
                       coalesce(round(sum(b.qty_on_hand * b.unit_cost), 2), 0) AS amount
                FROM erp.st_batch b
                JOIN erp.md_warehouse w ON w.id = b.warehouse_id
                """ + where + " GROUP BY w.code, w.name ORDER BY amount DESC",
                (rs, i) -> new WarehouseSummary(
                        rs.getString("code"),
                        rs.getString("name"),
                        rs.getBigDecimal("qty"),
                        rs.getBigDecimal("amount")), argArray);

        BigDecimal totalQty = warehouses.stream().map(WarehouseSummary::qty)
                .reduce(BigDecimal.ZERO, BigDecimal::add);
        BigDecimal totalAmount = warehouses.stream().map(WarehouseSummary::amount)
                .reduce(BigDecimal.ZERO, BigDecimal::add);
        int batchCount = warehouses.isEmpty() ? 0 : jdbc.queryForObject(
                "SELECT count(*) FROM erp.st_batch b "
                        + "JOIN erp.md_warehouse w ON w.id = b.warehouse_id" + where,
                Integer.class, argArray);
        int materialCount = warehouses.isEmpty() ? 0 : jdbc.queryForObject(
                "SELECT count(DISTINCT b.material_id) FROM erp.st_batch b "
                        + "JOIN erp.md_warehouse w ON w.id = b.warehouse_id" + where,
                Integer.class, argArray);
        int slowMoving = warehouses.isEmpty() ? 0 : jdbc.queryForObject(
                "SELECT count(*) FROM erp.st_batch b "
                        + "JOIN erp.md_warehouse w ON w.id = b.warehouse_id" + where
                        + " AND (current_date - b.in_date) >= 180",
                Integer.class, argArray);
        return new StockSummary(batchCount, materialCount, totalQty, totalAmount,
                slowMoving, warehouses);
    }
}
