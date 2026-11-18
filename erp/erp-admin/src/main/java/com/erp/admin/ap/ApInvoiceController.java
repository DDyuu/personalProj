package com.erp.admin.ap;

import com.erp.admin.security.DataScopeResolver;
import com.erp.admin.security.LoginUser;
import com.erp.admin.security.UserMapper;
import com.erp.ap.invoice.ApConflictException;
import com.erp.ap.invoice.ApInvoiceRepository;
import com.erp.ap.invoice.ApInvoiceService;
import com.erp.ap.invoice.ApNotFoundException;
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

@RestController
@RequestMapping("/api/ap/invoices")
public class ApInvoiceController {

    private final ApInvoiceService service;
    private final DataScopeResolver dataScopeResolver;
    private final UserMapper userMapper;

    public ApInvoiceController(ApInvoiceService service,
                               DataScopeResolver dataScopeResolver,
                               UserMapper userMapper) {
        this.service = service;
        this.dataScopeResolver = dataScopeResolver;
        this.userMapper = userMapper;
    }

    @GetMapping("")
    public List<ApInvoiceRepository.InvoiceHead> list(
            @RequestParam(value = "status", required = false) String status,
            @RequestParam(value = "limit", defaultValue = "50") int limit,
            Authentication authentication) {
        LoginUser user = currentUser(authentication);
        int safeLimit = Math.min(Math.max(limit, 1), 200);
        try {
            return service.list(status, safeLimit, scope(user));
        } catch (ApNotFoundException e) {
            throw new ResponseStatusException(HttpStatus.NOT_FOUND, e.getMessage());
        } catch (ApConflictException e) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, e.getMessage());
        } catch (IllegalArgumentException e) {
            throw new ResponseStatusException(HttpStatus.UNPROCESSABLE_ENTITY, e.getMessage());
        }
    }

    @GetMapping("/{id}")
    public ApInvoiceService.InvoiceView get(@PathVariable("id") long id,
                                            Authentication authentication) {
        LoginUser user = currentUser(authentication);
        try {
            return service.get(id, scope(user));
        } catch (ApNotFoundException e) {
            throw new ResponseStatusException(HttpStatus.NOT_FOUND, e.getMessage());
        } catch (ApConflictException e) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, e.getMessage());
        } catch (IllegalArgumentException e) {
            throw new ResponseStatusException(HttpStatus.UNPROCESSABLE_ENTITY, e.getMessage());
        }
    }

    @PostMapping("")
    @RequirePermission(Permissions.AP_INVOICE_CREATE)
    public ApInvoiceService.InvoiceView register(
            @RequestBody ApInvoiceService.RegisterRequest request,
            Authentication authentication) {
        LoginUser user = currentUser(authentication);
        try {
            return service.register(request, user.userId(), scope(user));
        } catch (ApNotFoundException e) {
            throw new ResponseStatusException(HttpStatus.NOT_FOUND, e.getMessage());
        } catch (ApConflictException e) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, e.getMessage());
        } catch (IllegalArgumentException e) {
            throw new ResponseStatusException(HttpStatus.UNPROCESSABLE_ENTITY, e.getMessage());
        }
    }

    @PostMapping("/{id}/approve")
    @RequirePermission(Permissions.AP_INVOICE_RELEASE)
    public ApInvoiceRepository.InvoiceHead approve(
            @PathVariable("id") long id,
            @RequestBody(required = false) Map<String, String> body,
            Authentication authentication) {
        LoginUser user = currentUser(authentication);
        String reason = body == null ? null : body.get("reason");
        try {
            return service.approve(id, reason, user.userId(), scope(user));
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
