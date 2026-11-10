package com.erp.agent.audit;

/**
 * 一次工具调用的审计记录。只保存结果摘要，不保存原始结果。
 */
public record ToolCallRecord(
        RunContext context,
        int seq,
        String toolName,
        String argsJson,
        String digest,
        RiskLevel risk,
        int durationMs,
        boolean ok) {
}
