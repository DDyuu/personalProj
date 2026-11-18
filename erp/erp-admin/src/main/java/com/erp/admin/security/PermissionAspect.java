package com.erp.admin.security;

import com.erp.admin.audit.AuditService;
import com.erp.common.security.RequirePermission;
import jakarta.servlet.ServletRequest;
import jakarta.servlet.ServletResponse;
import org.aspectj.lang.ProceedingJoinPoint;
import org.aspectj.lang.annotation.Around;
import org.aspectj.lang.annotation.Aspect;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.stereotype.Component;
import org.springframework.web.server.ResponseStatusException;

import java.util.ArrayList;
import java.util.List;

/**
 * 统一权限校验与操作审计。
 *
 * <p>放在控制器方法上，由 @RequirePermission 触发；权限判定在服务端完成，
 * 前端按钮显隐只作体验优化。审计失败不影响业务返回。</p>
 */
@Aspect
@Component
public class PermissionAspect {

    private final PermissionService permissionService;
    private final AuditService auditService;

    public PermissionAspect(PermissionService permissionService, AuditService auditService) {
        this.permissionService = permissionService;
        this.auditService = auditService;
    }

    @Around("@annotation(requirePermission)")
    public Object guard(ProceedingJoinPoint joinPoint,
                        RequirePermission requirePermission) throws Throwable {
        Long userId = currentUserId();
        String permissionCode = requirePermission.value();
        String operation = joinPoint.getSignature().getDeclaringType().getSimpleName()
                + "#" + joinPoint.getSignature().getName();

        if (userId == null) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "未登录");
        }

        Object params = auditParams(joinPoint.getArgs());
        if (!permissionService.has(userId, permissionCode)) {
            auditService.record(userId, "ui", permissionCode, operation,
                    null, null, params, "forbidden", "缺少权限");
            throw new ResponseStatusException(HttpStatus.FORBIDDEN,
                    "缺少权限: " + permissionCode);
        }

        try {
            Object result = joinPoint.proceed();
            auditService.record(userId, "ui", permissionCode, operation,
                    null, null, params, "ok", null);
            return result;
        } catch (Throwable throwable) {
            auditService.record(userId, "ui", permissionCode, operation,
                    null, null, params, "fail", throwable.getMessage());
            throw throwable;
        }
    }

    private Long currentUserId() {
        Authentication authentication = SecurityContextHolder.getContext().getAuthentication();
        if (authentication == null) {
            return null;
        }
        Object principal = authentication.getPrincipal();
        if (principal instanceof Long userId) {
            return userId;
        }
        if (principal instanceof Number number) {
            return number.longValue();
        }
        return null;
    }

    /** 只保留业务参数：跳过 Servlet 对象与 Authentication，避免审计里出现无意义字段。 */
    private List<Object> auditParams(Object[] args) {
        List<Object> values = new ArrayList<>();
        if (args == null) {
            return values;
        }
        for (Object arg : args) {
            if (arg == null
                    || arg instanceof Authentication
                    || arg instanceof ServletRequest
                    || arg instanceof ServletResponse) {
                continue;
            }
            values.add(arg);
        }
        return values;
    }
}
