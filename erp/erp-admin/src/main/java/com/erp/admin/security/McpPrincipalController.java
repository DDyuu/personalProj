package com.erp.admin.security;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.HexFormat;
import java.util.List;
import java.util.Map;

/**
 * MCP 侧凭证裁判。Python 不持有凭证表读权限，
 * 只把 Key 交过来换 principal，权限判定继续复用 DataScopeResolver。
 */
@RestController
@RequestMapping("/internal/agent")
public class McpPrincipalController {

    private final ApiKeyMapper apiKeyMapper;
    private final DataScopeResolver resolver;
    private final String internalToken;

    public McpPrincipalController(ApiKeyMapper apiKeyMapper,
                                  DataScopeResolver resolver,
                                  @Value("${erp.internal-token}") String internalToken) {
        this.apiKeyMapper = apiKeyMapper;
        this.resolver = resolver;
        this.internalToken = internalToken;
    }

    public record ExchangeRequest(String apiKey) {
    }

    public record PrincipalResponse(Long userId, String userName, List<Long> deptIds,
                                    String dataScope) {
    }

    @PostMapping(value = "/mcp-principal", produces = MediaType.APPLICATION_JSON_VALUE)
    public PrincipalResponse exchange(@RequestHeader("X-ERP-Internal-Token") String token,
                                      @RequestBody ExchangeRequest request) {
        if (!internalToken.equals(token)) {
            throw new ResponseStatusException(HttpStatus.FORBIDDEN, "invalid internal token");
        }
        if (request.apiKey() == null || request.apiKey().isBlank()) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "缺少 API Key");
        }

        String keyHash = sha256Hex(request.apiKey().trim());
        Map<String, Object> row = apiKeyMapper.findActiveByHash(keyHash);
        if (row == null) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "API Key 无效");
        }
        apiKeyMapper.touch(keyHash);

        Long userId = ((Number) row.get("user_id")).longValue();
        Long deptId = row.get("dept_id") == null ? null : ((Number) row.get("dept_id")).longValue();
        LoginUser user = resolver.resolve(userId,
                String.valueOf(row.get("user_name")),
                String.valueOf(row.get("nick_name")), deptId);
        return new PrincipalResponse(user.userId(), user.userName(), user.deptIds(),
                user.dataScope());
    }

    static String sha256Hex(String raw) {
        try {
            byte[] digest = MessageDigest.getInstance("SHA-256")
                    .digest(raw.getBytes(StandardCharsets.UTF_8));
            return HexFormat.of().formatHex(digest);
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException("SHA-256 不可用", e);
        }
    }
}
