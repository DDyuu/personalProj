package com.erp.admin.audit;

import com.erp.admin.security.UserMapper;
import com.erp.common.security.Permissions;
import com.erp.common.security.RequirePermission;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;
import java.util.Map;

/**
 * 管理中心：工具调用审计与用户读写记录。
 */
@RestController
@RequestMapping("/api/admin/audit")
public class AdminAuditController {

    private final AuditService auditService;
    private final UserMapper userMapper;

    public AdminAuditController(AuditService auditService, UserMapper userMapper) {
        this.auditService = auditService;
        this.userMapper = userMapper;
    }

    @GetMapping("/tool-calls")
    @RequirePermission(Permissions.AUDIT_READ)
    public List<Map<String, Object>> toolCalls(
            @RequestParam(value = "userId", required = false) Long userId,
            @RequestParam(value = "riskLevel", required = false) String riskLevel,
            @RequestParam(value = "toolName", required = false) String toolName,
            @RequestParam(value = "ok", required = false) Boolean ok,
            @RequestParam(value = "limit", defaultValue = "100") int limit) {
        return auditService.toolCalls(userId, riskLevel, toolName, ok, limit);
    }

    @GetMapping("/operations")
    @RequirePermission(Permissions.AUDIT_READ)
    public List<Map<String, Object>> operations(
            @RequestParam(value = "userId", required = false) Long userId,
            @RequestParam(value = "permissionCode", required = false) String permissionCode,
            @RequestParam(value = "resultStatus", required = false) String resultStatus,
            @RequestParam(value = "limit", defaultValue = "100") int limit) {
        return auditService.operations(userId, permissionCode, resultStatus, limit);
    }

    @GetMapping("/users")
    @RequirePermission(Permissions.AUDIT_READ)
    public List<Map<String, Object>> users() {
        return userMapper.findAllUsers();
    }
}
