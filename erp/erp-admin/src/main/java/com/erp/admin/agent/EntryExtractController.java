package com.erp.admin.agent;

import com.erp.admin.security.DataScopeResolver;
import com.erp.admin.security.LoginUser;
import com.erp.admin.security.UserMapper;
import com.erp.common.security.Permissions;
import com.erp.common.security.RequirePermission;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.Authentication;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

import java.util.HashMap;
import java.util.Map;

@RestController
@RequestMapping("/api/agent/entry")
public class EntryExtractController {

    public record ExtractRequest(String fileName, String contentType, String contentBase64) {
    }

    private final EntryExtractClient client;
    private final DataScopeResolver dataScopeResolver;
    private final UserMapper userMapper;

    public EntryExtractController(EntryExtractClient client,
                                  DataScopeResolver dataScopeResolver,
                                  UserMapper userMapper) {
        this.client = client;
        this.dataScopeResolver = dataScopeResolver;
        this.userMapper = userMapper;
    }

    @PostMapping("/extract")
    @RequirePermission(Permissions.AGENT_ENTRY_DRAFT)
    public Map<String, Object> extract(@RequestBody ExtractRequest request,
                                       Authentication authentication) {
        if (request.fileName() == null || request.contentBase64() == null
                || request.contentBase64().isBlank()) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "文件内容不能为空");
        }
        Long userId = (Long) authentication.getPrincipal();
        Map<String, Object> row = userMapper.findById(userId);
        if (row == null) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "用户不存在");
        }
        Long deptId = row.get("dept_id") == null ? null : ((Number) row.get("dept_id")).longValue();
        LoginUser user = dataScopeResolver.resolve(userId,
                String.valueOf(row.get("user_name")),
                String.valueOf(row.get("nick_name")), deptId);

        Map<String, Object> payload = new HashMap<>();
        payload.put("user_id", userId);
        payload.put("data_scope", user.dataScope());
        payload.put("dept_ids", user.deptIds());
        payload.put("file_name", request.fileName());
        payload.put("content_type", request.contentType() == null
                ? "text/plain" : request.contentType());
        payload.put("content_b64", request.contentBase64());
        try {
            return client.extract(payload);
        } catch (RuntimeException e) {
            throw new ResponseStatusException(HttpStatus.UNPROCESSABLE_ENTITY,
                    "文档解析失败：" + e.getMessage());
        }
    }
}
