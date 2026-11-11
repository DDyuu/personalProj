package com.erp.agent.entry;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.stereotype.Repository;

import java.math.BigDecimal;
import java.sql.Date;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import java.util.stream.Collectors;

@Repository
public class JdbcDocEntryRepository implements DocEntryRepository {

    private static final ObjectMapper MAPPER = new ObjectMapper();

    private final JdbcTemplate jdbc;

    public JdbcDocEntryRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    private static final RowMapper<Map<String, Object>> ACTION_MAPPER = (rs, i) -> {
        Map<String, Object> row = new LinkedHashMap<>();
        row.put("id", rs.getLong("id"));
        row.put("runId", rs.getString("run_id"));
        row.put("actionType", rs.getString("action_type"));
        row.put("status", rs.getString("status"));
        row.put("payload", readJson(rs.getString("payload")));
        row.put("approvedBy", rs.getObject("approved_by"));
        row.put("approvedAt", rs.getObject("approved_at"));
        row.put("createdAt", rs.getObject("created_at"));
        return row;
    };

    @Override
    public List<Map<String, Object>> listActions(String status, int limit) {
        int safeLimit = Math.max(1, Math.min(limit, 200));
        String base = "SELECT id, run_id, action_type, status, payload, approved_by, "
                + "approved_at, created_at FROM erp.agent_action ";
        if (status == null || status.isBlank()) {
            return jdbc.query(base + "ORDER BY id DESC LIMIT ?", ACTION_MAPPER, safeLimit);
        }
        return jdbc.query(base + "WHERE status = ? ORDER BY id DESC LIMIT ?",
                ACTION_MAPPER, status, safeLimit);
    }

    @Override
    public Optional<Map<String, Object>> findAction(long id) {
        List<Map<String, Object>> rows = jdbc.query(
                "SELECT id, run_id, action_type, status, payload, approved_by, "
                        + "approved_at, created_at FROM erp.agent_action WHERE id = ?",
                ACTION_MAPPER, id);
        return rows.stream().findFirst();
    }

    @Override
    public Optional<ActionRow> lockAction(long id) {
        List<ActionRow> rows = jdbc.query(
                "SELECT id, run_id, action_type, status, payload "
                        + "FROM erp.agent_action WHERE id = ? FOR UPDATE",
                (rs, i) -> new ActionRow(
                        rs.getLong("id"),
                        UUID.fromString(rs.getString("run_id")),
                        rs.getString("action_type"),
                        rs.getString("status"),
                        rs.getString("payload")),
                id);
        return rows.stream().findFirst();
    }

    @Override
    public Optional<PoHead> findApprovedPo(String poNo, List<Long> deptIds) {
        // deptIds == null 表示全量数据权限；空列表表示当前用户没有任何可见部门，必须拒绝。
        if (deptIds != null && deptIds.isEmpty()) {
            return Optional.empty();
        }
        StringBuilder sql = new StringBuilder(
                "SELECT id, po_no, status FROM erp.po_order "
                        + "WHERE po_no = ? AND status = 'APPROVED'");
        List<Object> args = new ArrayList<>();
        args.add(poNo);
        if (deptIds != null) {
            sql.append(" AND dept_id IN (")
                    .append(deptIds.stream().map(x -> "?").collect(Collectors.joining(",")))
                    .append(")");
            args.addAll(deptIds);
        }
        sql.append(" ORDER BY id DESC LIMIT 1");
        List<PoHead> rows = jdbc.query(sql.toString(),
                (rs, i) -> new PoHead(rs.getLong("id"), rs.getString("po_no"), rs.getString("status")),
                args.toArray());
        return rows.stream().findFirst();
    }

    @Override
    public Optional<PoLineRow> lockPoLine(long poLineId, long poId) {
        List<PoLineRow> rows = jdbc.query(
                "SELECT id, material_id, qty, received_qty, unit_price FROM erp.po_line "
                        + "WHERE id = ? AND po_id = ? FOR UPDATE",
                (rs, i) -> mapPoLine(rs), poLineId, poId);
        return rows.stream().findFirst();
    }

    @Override
    public Optional<PoLineRow> findPoLineByMaterial(long poId, Long materialId, String materialCode) {
        if (materialId == null && (materialCode == null || materialCode.isBlank())) {
            return Optional.empty();
        }
        List<Object> args = new ArrayList<>();
        StringBuilder sql = new StringBuilder(
                "SELECT pl.id, pl.material_id, pl.qty, pl.received_qty, pl.unit_price "
                        + "FROM erp.po_line pl JOIN erp.md_material m ON m.id = pl.material_id "
                        + "WHERE pl.po_id = ? AND (");
        args.add(poId);
        if (materialId != null) {
            sql.append("pl.material_id = ?");
            args.add(materialId);
            if (materialCode != null && !materialCode.isBlank()) {
                sql.append(" OR m.code = ?");
                args.add(materialCode);
            }
        } else {
            sql.append("m.code = ?");
            args.add(materialCode);
        }
        sql.append(") ORDER BY pl.id LIMIT 1 FOR UPDATE OF pl");
        List<PoLineRow> rows = jdbc.query(sql.toString(), (rs, i) -> mapPoLine(rs), args.toArray());
        return rows.stream().findFirst();
    }

    private static PoLineRow mapPoLine(ResultSet rs) throws SQLException {
        return new PoLineRow(
                rs.getLong("id"),
                rs.getLong("material_id"),
                rs.getBigDecimal("qty"),
                rs.getBigDecimal("received_qty"),
                rs.getBigDecimal("unit_price"));
    }

    @Override
    public Optional<WarehouseRow> findWarehouse(long warehouseId) {
        List<WarehouseRow> rows = jdbc.query(
                "SELECT id, code, name FROM erp.md_warehouse WHERE id = ?",
                (rs, i) -> new WarehouseRow(rs.getLong("id"), rs.getString("code"), rs.getString("name")),
                warehouseId);
        return rows.stream().findFirst();
    }

    @Override
    public Optional<WarehouseRow> defaultWarehouse() {
        List<WarehouseRow> rows = jdbc.query(
                "SELECT id, code, name FROM erp.md_warehouse ORDER BY id LIMIT 1",
                (rs, i) -> new WarehouseRow(rs.getLong("id"), rs.getString("code"), rs.getString("name")));
        return rows.stream().findFirst();
    }

    @Override
    public boolean existsGrn(String grnNo) {
        Integer count = jdbc.queryForObject(
                "SELECT count(*) FROM erp.grn_receipt WHERE grn_no = ?", Integer.class, grnNo);
        return count != null && count > 0;
    }

    @Override
    public long insertGrn(String grnNo, long poId, LocalDate receiptDate,
                          long warehouseId, long userId) {
        jdbc.update("INSERT INTO erp.grn_receipt "
                        + "(grn_no, po_id, receipt_date, warehouse_id, status, created_by, created_by_agent) "
                        + "VALUES (?, ?, ?, ?, 'DRAFT', ?, true)",
                grnNo, poId, Date.valueOf(receiptDate), warehouseId, userId);
        Long id = jdbc.queryForObject(
                "SELECT id FROM erp.grn_receipt WHERE grn_no = ?", Long.class, grnNo);
        if (id == null) {
            throw new IllegalStateException("收货单写入后未找到: " + grnNo);
        }
        return id;
    }

    @Override
    public void insertGrnLine(long grnId, long poLineId, long materialId,
                              BigDecimal qty, String batchNo, BigDecimal unitPrice) {
        jdbc.update("INSERT INTO erp.grn_line "
                        + "(grn_id, po_line_id, material_id, qty, batch_no, unit_price) "
                        + "VALUES (?, ?, ?, ?, ?, ?)",
                grnId, poLineId, materialId, qty, batchNo, unitPrice);
    }

    @Override
    public void markApproved(long actionId, long userId, String payloadJson) {
        jdbc.update("UPDATE erp.agent_action SET status = 'approved', approved_by = ?, "
                        + "approved_at = now(), payload = CAST(? AS jsonb) WHERE id = ?",
                userId, payloadJson, actionId);
    }

    @Override
    public void markRejected(long actionId, long userId, String payloadJson) {
        jdbc.update("UPDATE erp.agent_action SET status = 'rejected', approved_by = ?, "
                        + "approved_at = now(), payload = CAST(? AS jsonb) WHERE id = ?",
                userId, payloadJson, actionId);
    }

    private static Object readJson(String raw) {
        if (raw == null || raw.isBlank()) {
            return Map.of();
        }
        try {
            return MAPPER.readValue(raw, Map.class);
        } catch (Exception e) {
            return Map.of("_raw", raw);
        }
    }
}
