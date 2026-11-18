package com.erp.admin.ap;

import com.erp.admin.security.DataScopeResolver;
import com.erp.admin.security.LoginUser;
import com.erp.admin.security.UserMapper;
import com.erp.ap.accrual.ApAccrualRepository;
import com.erp.ap.accrual.ApAccrualService;
import com.erp.ap.invoice.ApConflictException;
import com.erp.ap.invoice.ApNotFoundException;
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
import org.springframework.web.server.ResponseStatusException;

import java.util.List;
import java.util.Map;

@RestController
@RequestMapping("/api/ap/accruals")
public class ApAccrualController {

    private final ApAccrualService service;
    private final DataScopeResolver dataScopeResolver;
    private final UserMapper userMapper;

    public ApAccrualController(ApAccrualService service,
                               DataScopeResolver dataScopeResolver,
                               UserMapper userMapper) {
        this.service = service;
        this.dataScopeResolver = dataScopeResolver;
        this.userMapper = userMapper;
    }

    @PostMapping("/generate")
    @RequirePermission(Permissions.AP_ACCRUAL_GENERATE)
    public ApAccrualService.GenerateResult generate(
            @RequestBody Map<String, String> body,
            Authentication authentication) {
        LoginUser user = currentUser(authentication);
        String period = body == null ? null : body.get("period");
        try {
            return service.generate(period, scope(user));
        } catch (ApNotFoundException e) {
            throw new ResponseStatusException(HttpStatus.NOT_FOUND, e.getMessage());
        } catch (ApConflictException e) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, e.getMessage());
        } catch (IllegalArgumentException e) {
            throw new ResponseStatusException(HttpStatus.UNPROCESSABLE_ENTITY, e.getMessage());
        }
    }

    @GetMapping("")
    public List<ApAccrualRepository.AccrualView> list(
            @RequestParam(value = "period", required = false) String period,
            @RequestParam(value = "status", required = false) String status,
            Authentication authentication) {
        LoginUser user = currentUser(authentication);
        try {
            return service.list(period, status, scope(user));
        } catch (ApNotFoundException e) {
            throw new ResponseStatusException(HttpStatus.NOT_FOUND, e.getMessage());
        } catch (ApConflictException e) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, e.getMessage());
        } catch (IllegalArgumentException e) {
            throw new ResponseStatusException(HttpStatus.UNPROCESSABLE_ENTITY, e.getMessage());
        }
    }

    private LoginUser currentUser(Authentication authentication) {
        if (authentication == null || authentication.getPrincipal() == null) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "未登录");
        }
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

    private static List<Long> scope(LoginUser user) {
        return "all".equals(user.dataScope()) ? null : user.deptIds();
    }
}
