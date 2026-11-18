package com.erp.admin.audit;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

import java.util.List;
import java.util.Locale;
import java.util.Map;

@Service
public class AuditService {

    private static final Logger log = LoggerFactory.getLogger(AuditService.class);
    private static final int MAX_PARAMS_LENGTH = 2000;

    private final AuditLogRepository repository;
    private final ObjectMapper objectMapper;

    public AuditService(AuditLogRepository repository, ObjectMapper objectMapper) {
        this.repository = repository;
        this.objectMapper = objectMapper;
    }

    /** 审计失败不能影响业务主流程，这里统一兜底并打告警日志。 */
    public void record(long userId,
                       String source,
                       String permissionCode,
                       String operation,
                       String targetType,
                       String targetId,
                       Object params,
                       String resultStatus,
                       String error) {
        record(userId, source, permissionCode, operation, targetType, targetId,
                params, resultStatus, error, null);
    }

    public void record(long userId,
                       String source,
                       String permissionCode,
                       String operation,
                       String targetType,
                       String targetId,
                       Object params,
                       String resultStatus,
                       String error,
                       Long approvalId) {
        try {
            repository.insertOperation(userId, source, permissionCode, operation,
                    targetType, targetId, toJson(params), resultStatus,
                    truncate(error, 500), approvalId);
        } catch (Exception e) {
            log.warn("操作审计落库失败 user={} permission={} operation={}: {}",
                    userId, permissionCode, operation, e.getMessage());
        }
    }

    public List<Map<String, Object>> operations(Long userId, String permissionCode,
                                                String resultStatus, int limit) {
        return repository.findOperations(userId, permissionCode, resultStatus, limit);
    }

    public List<Map<String, Object>> toolCalls(Long userId, String riskLevel,
                                               String toolName, Boolean ok, int limit) {
        return repository.findToolCalls(userId, riskLevel, toolName, ok, limit);
    }

    private String toJson(Object value) {
        if (value == null) {
            return null;
        }
        try {
            String json = objectMapper.writeValueAsString(mask(value));
            return json.length() > MAX_PARAMS_LENGTH
                    ? json.substring(0, MAX_PARAMS_LENGTH) + "…"
                    : json;
        } catch (Exception e) {
            return null;
        }
    }

    private Object mask(Object value) {
        if (value instanceof Map<?, ?> map) {
            Map<Object, Object> copy = new java.util.LinkedHashMap<>();
            map.forEach((key, item) -> {
                String name = String.valueOf(key).toLowerCase(Locale.ROOT);
                copy.put(key, isSensitive(name) ? "***" : mask(item));
            });
            return copy;
        }
        if (value instanceof Iterable<?> iterable) {
            List<Object> copy = new java.util.ArrayList<>();
            iterable.forEach(item -> copy.add(mask(item)));
            return copy;
        }
        if (value instanceof String text && text.length() > 512) {
            return "<string len=" + text.length() + ">";
        }
        return value;
    }

    private boolean isSensitive(String name) {
        return name.contains("password") || name.contains("secret")
                || name.contains("token") || name.contains("credential")
                || name.contains("apikey");
    }

    private String truncate(String text, int max) {
        if (text == null || text.length() <= max) {
            return text;
        }
        return text.substring(0, max);
    }
}
