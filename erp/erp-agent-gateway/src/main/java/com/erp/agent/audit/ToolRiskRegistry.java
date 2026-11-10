package com.erp.agent.audit;

import java.util.Set;

/**
 * 工具风险等级注册表。风险等级由工具名在服务端推导，绝不接受调用方自报，
 * 否则调用方给写操作传 READ 即可绕过 WRITE 拦截。
 */
public class ToolRiskRegistry {

    private static final Set<String> WRITE_TOOLS = Set.of(
            "post_receipt", "approve_po", "adjust_stock");

    private static final Set<String> DRAFT_TOOLS = Set.of(
            "create_receipt_draft", "create_po_draft");

    public RiskLevel resolve(String toolName) {
        if (WRITE_TOOLS.contains(toolName)) {
            return RiskLevel.WRITE;
        }
        if (DRAFT_TOOLS.contains(toolName)) {
            return RiskLevel.DRAFT;
        }
        return RiskLevel.READ;
    }
}
