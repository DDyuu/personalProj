package com.erp.trade.grn;

import com.erp.common.event.DomainEvent;
import com.erp.common.event.EventPublisher;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

@Service
public class GrnPostService {

    private final JdbcTemplate jdbc;
    private final EventPublisher eventPublisher;

    public GrnPostService(JdbcTemplate jdbc, EventPublisher eventPublisher) {
        this.jdbc = jdbc;
        this.eventPublisher = eventPublisher;
    }

    @Transactional
    public void post(long grnId) {
        List<Map<String, Object>> heads = jdbc.queryForList(
                "SELECT grn_no, po_id, status FROM erp.grn_receipt WHERE id = ? FOR UPDATE", grnId);
        if (heads.isEmpty()) {
            throw new IllegalArgumentException("grn not found: " + grnId);
        }
        Map<String, Object> head = heads.get(0);
        if (!"DRAFT".equals(head.get("status"))) {
            throw new IllegalStateException("grn is not DRAFT: " + head.get("grn_no"));
        }
        long poId = ((Number) head.get("po_id")).longValue();

        List<Map<String, Object>> lines = jdbc.queryForList(
                "SELECT gl.id, gl.po_line_id, gl.material_id, gl.qty, gl.batch_no, gl.unit_price "
                        + "FROM erp.grn_line gl WHERE gl.grn_id = ?", grnId);
        if (lines.isEmpty()) {
            throw new IllegalStateException("grn has no lines: " + head.get("grn_no"));
        }

        List<Map<String, Object>> eventLines = new ArrayList<>();
        for (Map<String, Object> line : lines) {
            long poLineId = ((Number) line.get("po_line_id")).longValue();
            BigDecimal qty = (BigDecimal) line.get("qty");
            long materialId = ((Number) line.get("material_id")).longValue();
            BigDecimal unitPrice = (BigDecimal) line.get("unit_price");

            // 必须在累加 received_qty 之前取 PO 行快照：R3 判超收要的是
            // 「本次收货量是否超过剩余可收量」，用订量会把分批收货漏判。
            Map<String, Object> poLine = jdbc.queryForMap(
                    "SELECT unit_price, qty, received_qty FROM erp.po_line WHERE id = ?", poLineId);
            BigDecimal poQty = (BigDecimal) poLine.get("qty");
            BigDecimal poReceivedQty = poLine.get("received_qty") == null
                    ? BigDecimal.ZERO : (BigDecimal) poLine.get("received_qty");
            BigDecimal poRemainingQty = poQty.subtract(poReceivedQty);

            // 批次入库：存在则累加，不存在则新建
            jdbc.update(
                    "INSERT INTO erp.st_batch (material_id, warehouse_id, batch_no, qty_on_hand, "
                            + "unit_cost, in_date) "
                            + "SELECT ?, warehouse_id, ?, ?, ?, receipt_date FROM erp.grn_receipt "
                            + "WHERE id = ? "
                            + "ON CONFLICT (material_id, warehouse_id, batch_no) DO UPDATE "
                            + "SET qty_on_hand = st_batch.qty_on_hand + EXCLUDED.qty_on_hand, "
                            + "unit_cost = EXCLUDED.unit_cost",
                    materialId, line.get("batch_no"), qty, unitPrice, grnId);

            Long batchId = jdbc.queryForObject(
                    "SELECT id FROM erp.st_batch WHERE material_id = ? AND warehouse_id = "
                            + "(SELECT warehouse_id FROM erp.grn_receipt WHERE id = ?) "
                            + "AND batch_no = ?",
                    Long.class, materialId, grnId, line.get("batch_no"));

            jdbc.update(
                    "INSERT INTO erp.st_movement (material_id, batch_id, move_type, qty, unit_cost, "
                            + "ref_type, ref_id) VALUES (?, ?, 'IN', ?, ?, 'GRN', ?)",
                    materialId, batchId, qty, unitPrice, grnId);

            jdbc.update("UPDATE erp.po_line SET received_qty = received_qty + ? WHERE id = ?",
                    qty, poLineId);

            eventLines.add(Map.of(
                    "materialId", materialId,
                    "qty", qty,
                    "grnUnitPrice", unitPrice,
                    "poUnitPrice", poLine.get("unit_price"),
                    "poQty", poQty,
                    "poRemainingQty", poRemainingQty));
        }

        jdbc.update("UPDATE erp.grn_receipt SET status = 'POSTED' WHERE id = ?", grnId);
        jdbc.update(
                "UPDATE erp.po_order o SET status = CASE WHEN NOT EXISTS ( "
                        + "  SELECT 1 FROM erp.po_line l WHERE l.po_id = o.id AND l.received_qty < l.qty "
                        + ") THEN 'CLOSED' ELSE o.status END WHERE o.id = ?", poId);

        eventPublisher.publish(DomainEvent.draft(
                "erp.grn.posted", "erp-trade", String.valueOf(head.get("grn_no")),
                Map.of("grnId", grnId,
                        "grnNo", head.get("grn_no"),
                        "poId", poId,
                        "lines", eventLines)));
    }
}
