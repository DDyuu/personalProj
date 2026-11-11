package com.erp.trade.po;

import com.erp.common.event.DomainEvent;
import com.erp.common.event.EventPublisher;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.jdbc.core.JdbcTemplate;

import java.util.HashMap;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class PoApproveServiceTest {

    private JdbcTemplate jdbc;
    private EventPublisher publisher;
    private PoApproveService service;

    @BeforeEach
    void setUp() {
        jdbc = mock(JdbcTemplate.class);
        publisher = mock(EventPublisher.class);
        service = new PoApproveService(jdbc, publisher);
    }

    @Test
    void shouldApproveDraftAndPublishEvent() {
        when(jdbc.queryForList(anyString(), eq(1L))).thenReturn(List.of(Map.of(
                "po_no", "PO-0001", "status", "DRAFT", "supplier_id", 1L,
                "expected_date", "2026-11-15", "total_amount", 10000)));

        service.approve(1L);

        verify(jdbc).update("UPDATE erp.po_order SET status = 'APPROVED' WHERE id = ?", 1L);
        ArgumentCaptor<DomainEvent> captor = ArgumentCaptor.forClass(DomainEvent.class);
        verify(publisher).publish(captor.capture());
        assertThat(captor.getValue().eventType()).isEqualTo("erp.po.approved");
        assertThat(captor.getValue().aggregateId()).isEqualTo("PO-0001");
        assertThat(captor.getValue().payload()).containsEntry("poNo", "PO-0001");
    }

    @Test
    void shouldPublishNullExpectedDateWhenAbsent() {
        Map<String, Object> po = new HashMap<>();
        po.put("po_no", "PO-0004");
        po.put("status", "DRAFT");
        po.put("supplier_id", 1L);
        po.put("expected_date", null);
        po.put("total_amount", 0);
        when(jdbc.queryForList(anyString(), eq(4L))).thenReturn(List.of(po));

        service.approve(4L);

        ArgumentCaptor<DomainEvent> captor = ArgumentCaptor.forClass(DomainEvent.class);
        verify(publisher).publish(captor.capture());
        assertThat(captor.getValue().payload()).containsKey("expectedDate");
        assertThat(captor.getValue().payload().get("expectedDate")).isNull();
    }

    @Test
    void shouldRejectNonDraft() {
        when(jdbc.queryForList(anyString(), eq(2L))).thenReturn(List.of(Map.of(
                "po_no", "PO-0002", "status", "APPROVED")));
        assertThatThrownBy(() -> service.approve(2L))
                .isInstanceOf(IllegalStateException.class);
        verify(publisher, never()).publish(any());
    }

    @Test
    void shouldRejectMissingPo() {
        when(jdbc.queryForList(anyString(), eq(3L))).thenReturn(List.of());
        assertThatThrownBy(() -> service.approve(3L))
                .isInstanceOf(IllegalArgumentException.class);
    }
}
