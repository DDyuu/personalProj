package com.erp.common.event;

import java.time.OffsetDateTime;
import java.util.Collections;
import java.util.Map;
import java.util.UUID;

/**
 * 领域事件信封。字段一旦发布不得修改语义，破坏性变更必须升 version。
 */
public record DomainEvent(
        UUID eventId,
        String eventType,
        OffsetDateTime occurredAt,
        String source,
        String aggregateId,
        int version,
        Map<String, Object> payload) {

    public static DomainEvent draft(String eventType,
                                    String source,
                                    String aggregateId,
                                    Map<String, Object> payload) {
        return new DomainEvent(
                UUID.randomUUID(),
                eventType,
                OffsetDateTime.now(),
                source,
                aggregateId,
                1,
                Collections.unmodifiableMap(payload));
    }
}
