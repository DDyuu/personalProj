package com.erp.common.security;

/**
 * 权限码常量，与 deploy/initdb/23_rbac_approval.sql 中的 sys_permission.code 保持一致。
 */
public final class Permissions {

    public static final String PO_READ = "po.read";
    public static final String PO_CREATE = "po.create";
    public static final String PO_APPROVE = "po.approve";

    public static final String GRN_READ = "grn.read";
    public static final String GRN_CREATE_DRAFT = "grn.create_draft";
    public static final String GRN_POST = "grn.post";

    public static final String INVENTORY_READ = "inventory.read";
    public static final String INVENTORY_ADJUST = "inventory.adjust";

    public static final String AP_INVOICE_READ = "ap.invoice.read";
    public static final String AP_INVOICE_CREATE = "ap.invoice.create";
    public static final String AP_INVOICE_RELEASE = "ap.invoice.release";
    public static final String AP_ACCRUAL_GENERATE = "ap.accrual.generate";

    public static final String ENTRY_DRAFT_CONFIRM = "entry.draft.confirm";

    public static final String SUPPLIER_RISK_READ = "supplier.risk.read";
    public static final String SUPPLIER_RISK_REVIEW = "supplier.risk.review";

    public static final String AGENT_ASK = "agent.ask";
    public static final String AGENT_TRACK = "agent.track";
    public static final String AGENT_ENTRY_DRAFT = "agent.entry.draft";

    public static final String APPROVAL_REQUEST = "approval.request";
    public static final String APPROVAL_DECIDE = "approval.decide";
    public static final String AUDIT_READ = "audit.read";
    public static final String RBAC_MANAGE = "rbac.manage";

    private Permissions() {
    }
}
