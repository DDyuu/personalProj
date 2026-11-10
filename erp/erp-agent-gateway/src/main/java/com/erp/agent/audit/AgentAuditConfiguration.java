package com.erp.agent.audit;

import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.jdbc.core.JdbcTemplate;

@Configuration
public class AgentAuditConfiguration {

    @Bean
    public AgentAuditRepository agentAuditRepository(JdbcTemplate jdbcTemplate) {
        return new JdbcAgentAuditRepository(jdbcTemplate);
    }

    @Bean
    public ToolRiskRegistry toolRiskRegistry() {
        return new ToolRiskRegistry();
    }

    @Bean
    public AgentAuditService agentAuditService(AgentAuditRepository repository,
                                               ToolRiskRegistry registry) {
        return new AgentAuditService(repository, registry);
    }
}
