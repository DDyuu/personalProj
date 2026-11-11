package com.erp.trade.po;

import com.erp.common.event.DomainEvent;
import com.erp.common.event.EventPublisher;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;

@Service
public class PoApproveService {

    private final JdbcTemplate jdbc;
    private final EventPublisher eventPublisher;

    public PoApproveService(JdbcTemplate jdbc, EventPublisher eventPublisher) {
        this.jdbc = jdbc;
        this.eventPublisher = eventPublisher;
    }

    @Transactional
    public void approve(long poId) {
        List<Map<String, Object>> rows = jdbc.queryForList(
                "SELECT po_no, status, supplier_id, expected_date, total_amount "
                        + "FROM erp.po_order WHERE id = ? FOR UPDATE", poId);
        if (rows.isEmpty()) {
            throw new IllegalArgumentException("po not found: " + poId);
        }
        Map<String, Object> po = rows.get(0);
        if (!"DRAFT".equals(po.get("status"))) {
            throw new IllegalStateException("po is not DRAFT: " + po.get("po_no"));
        }
        jdbc.update("UPDATE erp.po_order SET status = 'APPROVED' WHERE id = ?", poId);
        // expected_date 可空：不能 String.valueOf 出 "null" 字符串，
        // 用 LinkedHashMap 承载 null（Map.of 不接受 null 值）。
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("poId", poId);
        payload.put("poNo", po.get("po_no"));
        payload.put("supplierId", po.get("supplier_id"));
        payload.put("expectedDate", Objects.toString(po.get("expected_date"), null));
        payload.put("totalAmount", po.get("total_amount"));
        eventPublisher.publish(DomainEvent.draft(
                "erp.po.approved", "erp-trade", String.valueOf(po.get("po_no")), payload));
    }
}
