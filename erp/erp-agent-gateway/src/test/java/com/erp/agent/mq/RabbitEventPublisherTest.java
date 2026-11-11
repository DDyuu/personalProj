package com.erp.agent.mq;

import com.erp.common.event.DomainEvent;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.amqp.rabbit.core.RabbitTemplate;

import java.time.OffsetDateTime;
import java.util.Map;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;

class RabbitEventPublisherTest {

    private final RabbitTemplate template = mock(RabbitTemplate.class);
    private final RabbitEventPublisher publisher = new RabbitEventPublisher(template);

    private DomainEvent event(String type) {
        return new DomainEvent(UUID.randomUUID(), type, OffsetDateTime.now(),
                "erp-trade", "PO-0001", 1, Map.of("poNo", "PO-0001"));
    }

    @Test
    void shouldPublishToEventExchangeWithEventTypeAsRoutingKey() {
        DomainEvent event = event("erp.po.approved");
        publisher.publish(event);
        verify(template).convertAndSend(eq("erp.events"), eq("erp.po.approved"), eq(event));
    }

    @Test
    void shouldCarryEnvelopeFields() {
        DomainEvent event = event("erp.grn.posted");
        ArgumentCaptor<DomainEvent> captor = ArgumentCaptor.forClass(DomainEvent.class);
        publisher.publish(event);
        verify(template).convertAndSend(anyString(), anyString(), captor.capture());
        DomainEvent sent = captor.getValue();
        assertThat(sent.eventId()).isNotNull();
        assertThat(sent.version()).isEqualTo(1);
        assertThat(sent.payload()).containsKey("poNo");
    }
}
