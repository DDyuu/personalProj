package com.erp.admin.agent;

import com.erp.admin.security.DataScopeResolver;
import com.erp.admin.security.LoginUser;
import com.erp.admin.security.UserMapper;
import com.erp.common.security.Permissions;
import com.erp.common.security.RequirePermission;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.Authentication;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.client.ResourceAccessException;
import org.springframework.web.client.RestClientResponseException;
import org.springframework.web.server.ResponseStatusException;

import java.util.HashMap;
import java.util.List;
import java.util.Map;

/**
 * 供应商风险复核入口。供应商级指标跨部门，列表与复核要求全量数据权限；
 * 报告查询按角色过滤，采购员仍可看与自己相关的历史报告。
 */
@RestController
@RequestMapping("/api/agent/supplier-risk")
public class SupplierRiskController {

    public record ReviewRequest(String supplierCode, Integer periodDays, Boolean force) {
    }

    public record BatchReviewRequest(Integer periodDays, Integer limit,
                                     String minLevel, Boolean force) {
    }

    private final SupplierRiskClient client;
    private final DataScopeResolver dataScopeResolver;
    private final UserMapper userMapper;

    public SupplierRiskController(SupplierRiskClient client,
                                  DataScopeResolver dataScopeResolver,
                                  UserMapper userMapper) {
        this.client = client;
        this.dataScopeResolver = dataScopeResolver;
        this.userMapper = userMapper;
    }

    @GetMapping("/suppliers")
    public Map<String, Object> suppliers(
            @RequestParam(value = "days", defaultValue = "180") int days,
            @RequestParam(value = "limit", defaultValue = "50") int limit,
            Authentication authentication) {
        LoginUser user = requireAllScope(authentication);
        return call(() -> client.suppliers(days, limit, reportRole(user.userId())));
    }

    @PostMapping("/review")
    @RequirePermission(Permissions.SUPPLIER_RISK_REVIEW)
    public Map<String, Object> review(@RequestBody ReviewRequest request,
                                      Authentication authentication) {
        LoginUser user = requireAllScope(authentication);
        if (request.supplierCode() == null || request.supplierCode().isBlank()) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "supplierCode 不能为空");
        }
        Map<String, Object> payload = new HashMap<>();
        payload.put("supplier_code", request.supplierCode());
        payload.put("period_days", request.periodDays() == null ? 180 : request.periodDays());
        payload.put("force", Boolean.TRUE.equals(request.force()));
        payload.put("user_id", user.userId());
        payload.put("roles", userMapper.findRoleKeys(user.userId()));
        return call(() -> client.review(payload));
    }

    @PostMapping("/review-high-risk")
    @RequirePermission(Permissions.SUPPLIER_RISK_REVIEW)
    public Map<String, Object> reviewHighRisk(@RequestBody(required = false) BatchReviewRequest request,
                                              Authentication authentication) {
        LoginUser user = requireAllScope(authentication);
        BatchReviewRequest body = request == null
                ? new BatchReviewRequest(null, null, null, null) : request;
        Map<String, Object> payload = new HashMap<>();
        payload.put("period_days", body.periodDays() == null ? 180 : body.periodDays());
        payload.put("limit", body.limit() == null ? 5 : body.limit());
        payload.put("min_level", body.minLevel() == null ? "critical" : body.minLevel());
        payload.put("force", Boolean.TRUE.equals(body.force()));
        payload.put("user_id", user.userId());
        payload.put("roles", userMapper.findRoleKeys(user.userId()));
        return call(() -> client.reviewHighRisk(payload));
    }

    @GetMapping("/reports")
    public Map<String, Object> reports(
            @RequestParam(value = "limit", defaultValue = "20") int limit,
            Authentication authentication) {
        LoginUser user = currentUser(authentication);
        return call(() -> client.reports(reportRole(user.userId()), limit));
    }

    private String reportRole(Long userId) {
        List<String> roles = userMapper.findRoleKeys(userId);
        return roles.contains("admin") ? "admin" : roles.stream().findFirst().orElse("buyer");
    }

    private LoginUser requireAllScope(Authentication authentication) {
        LoginUser user = currentUser(authentication);
        if (!"all".equals(user.dataScope())) {
            throw new ResponseStatusException(HttpStatus.FORBIDDEN,
                    "供应商风险复核需要全量数据权限");
        }
        return user;
    }

    private LoginUser currentUser(Authentication authentication) {
        Long userId = (Long) authentication.getPrincipal();
        Map<String, Object> row = userMapper.findById(userId);
        if (row == null) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "用户不存在");
        }
        Long deptId = row.get("dept_id") == null ? null : ((Number) row.get("dept_id")).longValue();
        return dataScopeResolver.resolve(userId,
                String.valueOf(row.get("user_name")),
                String.valueOf(row.get("nick_name")), deptId);
    }

    private Map<String, Object> call(java.util.function.Supplier<Map<String, Object>> action) {
        try {
            return action.get();
        } catch (ResourceAccessException e) {
            throw new ResponseStatusException(HttpStatus.BAD_GATEWAY,
                    "agent-svc 连接失败：" + e.getMessage());
        } catch (RestClientResponseException e) {
            HttpStatus status = HttpStatus.resolve(e.getStatusCode().value());
            throw new ResponseStatusException(
                    status == null ? HttpStatus.UNPROCESSABLE_ENTITY : status,
                    e.getResponseBodyAsString());
        } catch (RuntimeException e) {
            throw new ResponseStatusException(HttpStatus.UNPROCESSABLE_ENTITY,
                    "供应商风险复核失败：" + e.getMessage());
        }
    }
}
