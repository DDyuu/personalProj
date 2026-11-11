package com.erp.stock.snapshot;

import com.erp.common.event.DomainEvent;
import com.erp.common.event.EventPublisher;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.jdbc.core.JdbcTemplate;

import java.time.LocalDate;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class SnapshotJobTest {

    @Test
    void shouldUpsertSnapshotAndPublishEvent() {
        JdbcTemplate jdbc = mock(JdbcTemplate.class);
        EventPublisher publisher = mock(EventPublisher.class);
        when(jdbc.update(anyString(), eq(LocalDate.of(2026, 11, 11)))).thenReturn(12);

        SnapshotJob job = new SnapshotJob(jdbc, publisher);
        int rows = job.run(LocalDate.of(2026, 11, 11));

        assertThat(rows).isEqualTo(12);
        verify(jdbc).update(anyString(), eq(LocalDate.of(2026, 11, 11)));
        ArgumentCaptor<DomainEvent> captor = ArgumentCaptor.forClass(DomainEvent.class);
        verify(publisher).publish(captor.capture());
        DomainEvent event = captor.getValue();
        assertThat(event.eventType()).isEqualTo("erp.stock.snapshot");
        assertThat(event.payload()).containsEntry("statDate", "2026-11-11");
        assertThat(event.source()).isEqualTo("erp-stock");
    }
}
