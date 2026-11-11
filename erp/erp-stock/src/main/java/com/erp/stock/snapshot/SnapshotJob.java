package com.erp.stock.snapshot;

import com.erp.common.event.DomainEvent;
import com.erp.common.event.EventPublisher;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDate;
import java.util.Map;

/**
 * 每日库存快照：汇总当日批次余额写入 st_snapshot，并发布 erp.stock.snapshot。
 * 演示环境的巡检触发点——消费侧拿到事件后跑呆滞与周转规则。
 */
@Component
@ConditionalOnProperty(name = "erp.snapshot-job.enabled", havingValue = "true", matchIfMissing = true)
public class SnapshotJob {

    private final JdbcTemplate jdbc;
    private final EventPublisher eventPublisher;

    public SnapshotJob(JdbcTemplate jdbc, EventPublisher eventPublisher) {
        this.jdbc = jdbc;
        this.eventPublisher = eventPublisher;
    }

    @Scheduled(cron = "0 50 23 * * ?", zone = "Asia/Shanghai")
    @Transactional
    public void runDaily() {
        run(LocalDate.now(java.time.ZoneId.of("Asia/Shanghai")));
    }

    public int run(LocalDate statDate) {
        int inserted = jdbc.update(
                "INSERT INTO erp.st_snapshot (stat_date, material_id, warehouse_id, qty, amount) "
                        + "SELECT ?, material_id, warehouse_id, SUM(qty_on_hand), "
                        + "ROUND(SUM(qty_on_hand * unit_cost), 2) "
                        + "FROM erp.st_batch WHERE qty_on_hand > 0 "
                        + "GROUP BY material_id, warehouse_id "
                        + "ON CONFLICT (stat_date, material_id, warehouse_id) DO UPDATE "
                        + "SET qty = EXCLUDED.qty, amount = EXCLUDED.amount",
                statDate);
        eventPublisher.publish(DomainEvent.draft(
                "erp.stock.snapshot", "erp-stock", statDate.toString(),
                Map.of("statDate", statDate.toString(), "rows", inserted)));
        return inserted;
    }
}
