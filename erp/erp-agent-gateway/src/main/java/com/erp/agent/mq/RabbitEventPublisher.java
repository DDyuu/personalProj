package com.erp.agent.mq;

import com.erp.common.event.DomainEvent;
import com.erp.common.event.EventPublisher;
import org.springframework.amqp.rabbit.core.RabbitTemplate;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;

/**
 * EventPublisher 的 RabbitMQ 实现。routing key 即事件类型。
 * 在当前事务提交后再发布：事务回滚时不留下幽灵事件。
 * 无事务时立即发布（内部触发、演示脚本场景）。
 */
public class RabbitEventPublisher implements EventPublisher {

    private final RabbitTemplate rabbitTemplate;

    public RabbitEventPublisher(RabbitTemplate rabbitTemplate) {
        this.rabbitTemplate = rabbitTemplate;
    }

    @Override
    public void publish(DomainEvent event) {
        if (TransactionSynchronizationManager.isSynchronizationActive()) {
            TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization() {
                @Override
                public void afterCommit() {
                    doPublish(event);
                }
            });
        } else {
            doPublish(event);
        }
    }

    private void doPublish(DomainEvent event) {
        rabbitTemplate.convertAndSend(RabbitEventConfig.EVENT_EXCHANGE, event.eventType(), event);
    }
}
