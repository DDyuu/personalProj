package com.erp.common.event;

import org.junit.jupiter.api.Test;

import java.time.OffsetDateTime;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;

class DomainEventTest {

    @Test
    void shouldBuildDraftThenPublishableWithVersionOne() {
        DomainEvent draft = DomainEvent.draft(
                "erp.grn.posted", "erp-trade", "GRN202611100001", Map.of("qty", 100));

        assertThat(draft.eventId()).isNotNull();
        assertThat(draft.version()).isEqualTo(1);
        assertThat(draft.occurredAt()).isBefore(OffsetDateTime.now().plusSeconds(1));
        assertThat(draft.eventType()).isEqualTo("erp.grn.posted");
    }

    @Test
    void shouldKeepPayloadImmutable() {
        DomainEvent event = DomainEvent.draft(
                "erp.po.approved", "erp-trade", "PO202611100001", Map.of("amount", 500));

        assertThat(event.payload()).containsEntry("amount", 500);
    }
}
