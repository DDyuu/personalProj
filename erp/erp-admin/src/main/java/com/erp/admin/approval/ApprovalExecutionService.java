package com.erp.admin.approval;

import com.erp.admin.audit.AuditService;
import com.erp.admin.security.DataScopeResolver;
import com.erp.admin.security.LoginUser;
import com.erp.admin.security.UserMapper;
import com.erp.ap.accrual.ApAccrualService;
import com.erp.ap.invoice.ApInvoiceService;
import com.erp.trade.grn.GrnPostService;
import com.erp.trade.po.PoApproveService;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.web.server.ResponseStatusException;

import java.util.List;
import java.util.Map;

/**
 * 审批通过后的唯一执行通道。按请求快照执行，执行结果回写审批单。
 */
@Service
public class ApprovalExecutionService {

    public static final String ACTION_APPROVE_PO = "approve_po";
    public static final String ACTION_POST_GRN = "post_grn";
    public static final String ACTION_RELEASE_INVOICE = "release_invoice";
    public static final String ACTION_GENERATE_ACCRUAL = "generate_accrual";

    private final ApprovalRepository approvalRepository;
    private final PoApproveService poApproveService;
    private final GrnPostService grnPostService;
    private final ApInvoiceService apInvoiceService;
    private final ApAccrualService apAccrualService;
    private final DataScopeResolver dataScopeResolver;
    private final UserMapper userMapper;
    private final AuditService auditService;
    private final ObjectMapper objectMapper;

    public ApprovalExecutionService(ApprovalRepository approvalRepository,
                                    PoApproveService poApproveService,
                                    GrnPostService grnPostService,
                                    ApInvoiceService apInvoiceService,
                                    ApAccrualService apAccrualService,
                                    DataScopeResolver dataScopeResolver,
                                    UserMapper userMapper,
                                    AuditService auditService,
                                    ObjectMapper objectMapper) {
        this.approvalRepository = approvalRepository;
        this.poApproveService = poApproveService;
        this.grnPostService = grnPostService;
        this.apInvoiceService = apInvoiceService;
        this.apAccrualService = apAccrualService;
        this.dataScopeResolver = dataScopeResolver;
        this.userMapper = userMapper;
        this.auditService = auditService;
        this.objectMapper = objectMapper;
    }

    public Map<String, Object> execute(long id, long approverId) {
        Map<String, Object> row = approvalRepository.find(id)
                .orElseThrow(() -> new ResponseStatusException(
                        HttpStatus.NOT_FOUND, "审批请求不存在: " + id));
        String status = String.valueOf(row.get("status"));
        if (!"approved".equals(status)) {
            // 已执行或已失败时保持幂等，不重复执行业务动作。
            return row;
        }

        String permissionCode = String.valueOf(row.get("permission_code"));
        String actionType = String.valueOf(row.get("action_type"));
        String targetType = String.valueOf(row.get("target_type"));
        String targetId = String.valueOf(row.get("target_id"));

        approvalRepository.markExecuting(id);
        try {
            Object result = dispatch(actionType, row, approverId);
            approvalRepository.markExecuted(id, toJson(result));
            auditService.record(approverId, "ui", permissionCode,
                    "approval:" + actionType, targetType, targetId,
                    row.get("payload"), "ok", null, id);
        } catch (Exception e) {
            approvalRepository.markFailed(id, e.getMessage());
            auditService.record(approverId, "ui", permissionCode,
                    "approval:" + actionType, targetType, targetId,
                    row.get("payload"), "fail", e.getMessage(), id);
        }
        return approvalRepository.find(id).orElse(row);
    }

    private Object dispatch(String actionType, Map<String, Object> row, long approverId) {
        Map<String, Object> payload = readPayload(row.get("payload"));
        String targetId = String.valueOf(row.get("target_id"));
        switch (actionType) {
            case ACTION_APPROVE_PO -> {
                poApproveService.approve(parseId(targetId, "采购单"));
                return Map.of("poId", targetId);
            }
            case ACTION_POST_GRN -> {
                grnPostService.post(parseId(targetId, "收货单"));
                return Map.of("grnId", targetId);
            }
            case ACTION_RELEASE_INVOICE -> {
                String reason = payload.get("reason") == null
                        ? null : String.valueOf(payload.get("reason"));
                apInvoiceService.approve(parseId(targetId, "发票"), reason,
                        approverId, scopeOf(approverId));
                return Map.of("invoiceId", targetId);
            }
            case ACTION_GENERATE_ACCRUAL -> {
                String period = payload.get("period") == null
                        ? null : String.valueOf(payload.get("period"));
                ApAccrualService.GenerateResult result =
                        apAccrualService.generate(period, scopeOf(approverId));
                return result;
            }
            default -> throw new IllegalStateException("不支持的动作类型: " + actionType);
        }
    }

    private long parseId(String value, String label) {
        try {
            return Long.parseLong(value);
        } catch (NumberFormatException e) {
            throw new IllegalArgumentException(label + "编号不合法: " + value);
        }
    }

    private List<Long> scopeOf(long userId) {
        Map<String, Object> row = userMapper.findById(userId);
        if (row == null) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "用户不存在");
        }
        Long deptId = row.get("dept_id") == null
                ? null : ((Number) row.get("dept_id")).longValue();
        LoginUser user = dataScopeResolver.resolve(userId,
                String.valueOf(row.get("user_name")),
                String.valueOf(row.get("nick_name")), deptId);
        return "all".equals(user.dataScope()) ? null : user.deptIds();
    }

    @SuppressWarnings("unchecked")
    private Map<String, Object> readPayload(Object value) {
        if (value instanceof Map<?, ?> map) {
            return (Map<String, Object>) map;
        }
        if (value instanceof String json && !json.isBlank()) {
            try {
                return objectMapper.readValue(json, Map.class);
            } catch (Exception e) {
                return Map.of();
            }
        }
        return Map.of();
    }

    private String toJson(Object value) {
        try {
            return objectMapper.writeValueAsString(value == null ? Map.of() : value);
        } catch (Exception e) {
            return "{}";
        }
    }
}
