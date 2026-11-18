package com.erp.admin.approval;

import com.erp.admin.security.PermissionRepository;
import com.erp.common.security.Permissions;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.sql.Timestamp;
import java.time.Duration;
import java.time.Instant;
import java.util.HexFormat;
import java.util.List;
import java.util.Map;

@Service
public class ApprovalService {

    public static final Duration TTL = Duration.ofHours(48);

    /** 权限码与动作类型的唯一映射，避免用低风险权限提交高风险动作。 */
    private static final Map<String, String> ACTION_BY_PERMISSION = Map.of(
            Permissions.PO_APPROVE, ApprovalExecutionService.ACTION_APPROVE_PO,
            Permissions.GRN_POST, ApprovalExecutionService.ACTION_POST_GRN,
            Permissions.AP_INVOICE_RELEASE, ApprovalExecutionService.ACTION_RELEASE_INVOICE,
            Permissions.AP_ACCRUAL_GENERATE, ApprovalExecutionService.ACTION_GENERATE_ACCRUAL
    );

    private final ApprovalRepository approvalRepository;
    private final PermissionRepository permissionRepository;
    private final ObjectMapper objectMapper;

    public ApprovalService(ApprovalRepository approvalRepository,
                           PermissionRepository permissionRepository,
                           ObjectMapper objectMapper) {
        this.approvalRepository = approvalRepository;
        this.permissionRepository = permissionRepository;
        this.objectMapper = objectMapper;
    }

    public Map<String, Object> create(String permissionCode,
                                      String actionType,
                                      String targetType,
                                      String targetId,
                                      Map<String, Object> payload,
                                      String reason,
                                      long requestedBy) {
        PermissionRepository.PermissionRule rule = permissionRepository.findRule(permissionCode)
                .orElseThrow(() -> new ResponseStatusException(
                        HttpStatus.BAD_REQUEST, "未知权限码: " + permissionCode));
        if (rule.adminOnly() || !rule.approvalRequired()) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST,
                    "该操作不允许走审批: " + permissionCode);
        }
        String expectedAction = ACTION_BY_PERMISSION.get(permissionCode);
        if (expectedAction == null || !expectedAction.equals(actionType)) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST,
                    "动作类型与权限不匹配: " + actionType);
        }
        if (targetType == null || targetType.isBlank()
                || targetId == null || targetId.isBlank()) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST,
                    "缺少目标单据");
        }
        if (permissionRepository.findCodesByUserId(requestedBy).contains(permissionCode)) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST,
                    "当前账号可直接执行该操作，无需申请审批");
        }

        String payloadJson = toJson(payload == null ? Map.of() : payload);
        long id = approvalRepository.insert("ui", permissionCode, actionType,
                targetType, targetId, payloadJson, digest(payloadJson), reason,
                requestedBy, Timestamp.from(Instant.now().plus(TTL)));
        return approvalRepository.find(id)
                .orElseThrow(() -> new IllegalStateException("审批请求创建失败"));
    }

    public List<Map<String, Object>> mine(long userId, String status, int limit) {
        return approvalRepository.findMine(userId, status, limit);
    }

    public List<Map<String, Object>> list(String status, Long userId,
                                          int limit, int offset) {
        return approvalRepository.findAll(status, userId, limit, offset);
    }

    public Map<String, Object> get(long id) {
        return approvalRepository.find(id)
                .orElseThrow(() -> new ResponseStatusException(
                        HttpStatus.NOT_FOUND, "审批请求不存在: " + id));
    }

    public long pendingCount() {
        return approvalRepository.countPending();
    }

    /**
     * 审批结论。返回状态已是 approved 时，由调用方继续执行；
     * 这里只负责状态机与四眼原则，不执行具体业务。
     */
    @Transactional
    public Map<String, Object> decide(long id, long decidedBy,
                                      boolean approved, String note) {
        Map<String, Object> row = approvalRepository.lock(id)
                .orElseThrow(() -> new ResponseStatusException(
                        HttpStatus.NOT_FOUND, "审批请求不存在: " + id));
        String status = String.valueOf(row.get("status"));
        if (!"pending".equals(status)) {
            throw new ResponseStatusException(HttpStatus.CONFLICT,
                    "审批请求已处理: " + status);
        }
        Object expiresAt = row.get("expires_at");
        if (expiresAt instanceof Timestamp timestamp
                && timestamp.toInstant().isBefore(Instant.now())) {
            approvalRepository.markExpired(id);
            throw new ResponseStatusException(HttpStatus.CONFLICT, "审批请求已过期");
        }
        long requestedBy = ((Number) row.get("requested_by")).longValue();
        if (requestedBy == decidedBy) {
            throw new ResponseStatusException(HttpStatus.CONFLICT,
                    "不能审批自己发起的请求");
        }
        approvalRepository.updateDecision(id,
                approved ? "approved" : "rejected", decidedBy, note);
        return get(id);
    }

    private String toJson(Object value) {
        try {
            return objectMapper.writeValueAsString(value);
        } catch (Exception e) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "参数序列化失败");
        }
    }

    private String digest(String json) {
        try {
            MessageDigest digest = MessageDigest.getInstance("SHA-256");
            return HexFormat.of().formatHex(digest.digest(json.getBytes(StandardCharsets.UTF_8)));
        } catch (Exception e) {
            return null;
        }
    }
}
