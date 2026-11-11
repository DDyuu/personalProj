package com.erp.agent.report;

import org.springframework.context.annotation.Configuration;

@Configuration
public class AgentReportConfiguration {
    // JdbcAgentReportRepository 用 @Repository 构造注入，无需额外 Bean；
    // 保留配置类以便后续装配替换（如内存仓库用于测试）。
}
