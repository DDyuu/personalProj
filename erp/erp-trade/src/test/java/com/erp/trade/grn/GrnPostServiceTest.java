package com.erp.trade.grn;

import com.erp.common.event.DomainEvent;
import com.erp.common.event.EventPublisher;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.mockito.InOrder;
import org.springframework.jdbc.core.JdbcTemplate;

import java.math.BigDecimal;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.contains;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.inOrder;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class GrnPostServiceTest {

    private JdbcTemplate jdbc;
    private EventPublisher publisher;
    private GrnPostService service;

    @BeforeEach
    void setUp() {
        jdbc = mock(JdbcTemplate.class);
        publisher = mock(EventPublisher.class);
        service = new GrnPostService(jdbc, publisher);
    }

    private void stubHead() {
        when(jdbc.queryForList(contains("FROM erp.grn_receipt"), eq(10L))).thenReturn(List.of(Map.of(
                "grn_no", "GRN-0001", "po_id", 1L, "status", "DRAFT")));
        when(jdbc.queryForList(contains("FROM erp.grn_line"), eq(10L))).thenReturn(List.of(Map.of(
                "id", 100L, "po_line_id", 200L, "material_id", 5L,
                "qty", new BigDecimal("50"), "batch_no", "B20261111",
                "unit_price", new BigDecimal("12.00"))));
    }

    @Test
    void shouldPostLinesUpdateStockAndPublishEvent() {
        stubHead();
        when(jdbc.queryForObject(anyString(), eq(Long.class), any(Object[].class)))
                .thenReturn(999L);
        when(jdbc.queryForMap(anyString(), eq(200L)))
                .thenReturn(Map.of("unit_price", new BigDecimal("10.00"),
                "qty", new BigDecimal("100"), "received_qty", new BigDecimal("80")));

        service.post(10L);

        verify(jdbc).update(eq("UPDATE erp.grn_receipt SET status = 'POSTED' WHERE id = ?"), eq(10L));
        ArgumentCaptor<DomainEvent> captor = ArgumentCaptor.forClass(DomainEvent.class);
        verify(publisher).publish(captor.capture());
        DomainEvent event = captor.getValue();
        assertThat(event.eventType()).isEqualTo("erp.grn.posted");
        assertThat(event.payload()).containsEntry("grnNo", "GRN-0001");
        assertThat(String.valueOf(event.payload().get("lines")))
                .contains("12.00").contains("10.00");

        Map<?, ?> line = (Map<?, ?>) ((List<?>) event.payload().get("lines")).get(0);
        // 剩余可收量必须取「累加 received_qty 之前」的快照：100 - 80 = 20
        assertThat((BigDecimal) line.get("poRemainingQty")).isEqualByComparingTo("20");
        assertThat((BigDecimal) line.get("poQty")).isEqualByComparingTo("100");

        InOrder inOrder = inOrder(jdbc);
        inOrder.verify(jdbc).queryForMap(anyString(), eq(200L));
        inOrder.verify(jdbc).update(contains("SET received_qty = received_qty + ?"),
                any(BigDecimal.class), eq(200L));
    }

    @Test
    void shouldPublishRemainingQtyThatShrinksAcrossTwoReceipts() {
        // 第一次收货前剩余 100 - 40 = 60，本次收 50 不超；第二次收货前剩余 100 - 90 = 10
        stubHead();
        when(jdbc.queryForObject(anyString(), eq(Long.class), any(Object[].class)))
                .thenReturn(999L);
        when(jdbc.queryForMap(anyString(), eq(200L)))
                .thenReturn(Map.of("unit_price", new BigDecimal("10.00"),
                        "qty", new BigDecimal("100"), "received_qty", new BigDecimal("90")));

        service.post(10L);

        ArgumentCaptor<DomainEvent> captor = ArgumentCaptor.forClass(DomainEvent.class);
        verify(publisher).publish(captor.capture());
        Map<?, ?> line = (Map<?, ?>) ((List<?>) captor.getValue().payload().get("lines")).get(0);
        assertThat((BigDecimal) line.get("poRemainingQty")).isEqualByComparingTo("10");
    }

    @Test
    void shouldRejectGrnWithoutLines() {
        when(jdbc.queryForList(contains("FROM erp.grn_receipt"), eq(11L))).thenReturn(List.of(Map.of(
                "grn_no", "GRN-0002", "po_id", 1L, "status", "DRAFT")));
        when(jdbc.queryForList(contains("FROM erp.grn_line"), eq(11L))).thenReturn(List.of());
        assertThatThrownBy(() -> service.post(11L))
                .isInstanceOf(IllegalStateException.class);
        verify(publisher, never()).publish(any());
    }
}
