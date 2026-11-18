package com.erp.admin.approval;

import com.erp.common.security.Permissions;
import com.erp.common.security.RequirePermission;
import org.springframework.security.core.Authentication;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;
import java.util.Map;

/**
 * 采购员发起敏感操作审批，并查看自己的申请状态。
 */
@RestController
@RequestMapping("/api/approvals")
public class ApprovalController {

    public record CreateApprovalRequest(String permissionCode,
                                        String actionType,
                                        String targetType,
                                        String targetId,
                                        Map<String, Object> payload,
                                        String reason) {
    }

    private final ApprovalService approvalService;

    public ApprovalController(ApprovalService approvalService) {
        this.approvalService = approvalService;
    }

    @PostMapping("")
    @RequirePermission(Permissions.APPROVAL_REQUEST)
    public Map<String, Object> create(@RequestBody CreateApprovalRequest request,
                                      Authentication authentication) {
        Long userId = (Long) authentication.getPrincipal();
        return approvalService.create(request.permissionCode(), request.actionType(),
                request.targetType(), request.targetId(), request.payload(),
                request.reason(), userId);
    }

    @GetMapping("/mine")
    @RequirePermission(Permissions.APPROVAL_REQUEST)
    public List<Map<String, Object>> mine(
            @RequestParam(value = "status", required = false) String status,
            @RequestParam(value = "limit", defaultValue = "50") int limit,
            Authentication authentication) {
        Long userId = (Long) authentication.getPrincipal();
        return approvalService.mine(userId, status, limit);
    }
}
