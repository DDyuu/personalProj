package com.erp.admin.approval;

import com.erp.common.security.Permissions;
import com.erp.common.security.RequirePermission;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.Authentication;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

import java.util.List;
import java.util.Map;

/**
 * 管理中心：敏感操作审批队列。
 */
@RestController
@RequestMapping("/api/admin/approvals")
public class AdminApprovalController {

    public record DecisionRequest(String note) {
    }

    private final ApprovalService approvalService;
    private final ApprovalExecutionService executionService;

    public AdminApprovalController(ApprovalService approvalService,
                                   ApprovalExecutionService executionService) {
        this.approvalService = approvalService;
        this.executionService = executionService;
    }

    @GetMapping("")
    @RequirePermission(Permissions.AUDIT_READ)
    public List<Map<String, Object>> list(
            @RequestParam(value = "status", required = false) String status,
            @RequestParam(value = "userId", required = false) Long userId,
            @RequestParam(value = "limit", defaultValue = "50") int limit,
            @RequestParam(value = "offset", defaultValue = "0") int offset) {
        return approvalService.list(status, userId, limit, offset);
    }

    @GetMapping("/pending-count")
    @RequirePermission(Permissions.AUDIT_READ)
    public Map<String, Object> pendingCount() {
        return Map.of("count", approvalService.pendingCount());
    }

    @GetMapping("/{id}")
    @RequirePermission(Permissions.AUDIT_READ)
    public Map<String, Object> get(@PathVariable("id") long id) {
        return approvalService.get(id);
    }

    @PostMapping("/{id}/approve")
    @RequirePermission(Permissions.APPROVAL_DECIDE)
    public Map<String, Object> approve(@PathVariable("id") long id,
                                       @RequestBody(required = false) DecisionRequest request,
                                       Authentication authentication) {
        Long approverId = (Long) authentication.getPrincipal();
        Map<String, Object> decided = approvalService.decide(id, approverId, true,
                request == null ? null : request.note());
        if ("approved".equals(String.valueOf(decided.get("status")))) {
            return executionService.execute(id, approverId);
        }
        return decided;
    }

    @PostMapping("/{id}/reject")
    @RequirePermission(Permissions.APPROVAL_DECIDE)
    public Map<String, Object> reject(@PathVariable("id") long id,
                                      @RequestBody(required = false) DecisionRequest request,
                                      Authentication authentication) {
        String note = request == null ? null : request.note();
        if (note == null || note.isBlank()) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "驳回必须填写理由");
        }
        Long approverId = (Long) authentication.getPrincipal();
        return approvalService.decide(id, approverId, false, note);
    }
}
