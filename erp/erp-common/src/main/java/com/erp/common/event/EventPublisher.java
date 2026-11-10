package com.erp.common.event;

/**
 * 事件发布端口。具体实现由 erp-agent-gateway 提供（RabbitMQ），
 * 业务模块只依赖本接口，不依赖消息中间件。
 */
public interface EventPublisher {

    void publish(DomainEvent event);
}
