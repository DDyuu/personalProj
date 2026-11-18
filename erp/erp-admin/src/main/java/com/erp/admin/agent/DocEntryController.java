package com.erp.admin.agent;

import com.erp.admin.security.DataScopeResolver;
import com.erp.admin.security.LoginUser;
import com.erp.admin.security.UserMapper;
import com.erp.agent.entry.DocEntryService;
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
@RequestMapping("/api/agent/entry")
public class DocEntryController {

    private final DocEntryService service;
    private final DataScopeResolver dataScopeResolver;
    private final UserMapper userMapper;

    public DocEntryController(DocEntryService service,
                              DataScopeResolver dataScopeResolver,
                              UserMapper userMapper) {
        this.service = service;
        this.dataScopeResolver = dataScopeResolver;
        this.userMapper = userMapper;
    }

    @GetMapping("/actions")
    public List<Map<String, Object>> actions(
            @RequestParam(value = "status", required = false, defaultValue = "pending") String status,
            @RequestParam(value = "limit", required = false, defaultValue = "50") int limit) {
        return service.list(status, limit);
    }

    @GetMapping("/actions/{id}")
    public Map<String, Object> action(@PathVariable("id") long id) {
        return service.get(id);
    }

    @PostMapping("/actions/{id}/approve")
    @RequirePermission(Permissions.ENTRY_DRAFT_CONFIRM)
    public Map<String, Object> approve(@PathVariable("id") long id,
                                       @RequestBody DocEntryService.ApproveRequest request,
                                       Authentication authentication) {
        LoginUser user = currentUser(authentication);
        try {
            return service.approve(id, request, user.userId(), user.deptIds(),
                    "all".equals(user.dataScope()));
        } catch (IllegalStateException e) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, e.getMessage());
        } catch (IllegalArgumentException e) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, e.getMessage());
        }
    }

    @PostMapping("/actions/{id}/reject")
    @RequirePermission(Permissions.ENTRY_DRAFT_CONFIRM)
    public Map<String, Object> reject(@PathVariable("id") long id,
                                      @RequestBody(required = false) Map<String, String> body,
                                      Authentication authentication) {
        LoginUser user = currentUser(authentication);
        try {
            return service.reject(id, body == null ? null : body.get("reason"), user.userId());
        } catch (IllegalStateException e) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, e.getMessage());
        } catch (IllegalArgumentException e) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, e.getMessage());
        }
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
}
