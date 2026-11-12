package com.erp.agent.audit;

import com.erp.agent.entry.DocEntryService;
import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

import java.util.Map;
import java.util.UUID;

/**
 * 待确认动作入口。DRAFT 级工具只能在这里留下 pending 记录，不会触碰任何业务表；
 * 真正的业务写入必须等待人工审批后由其他通道执行。
 */
@RestController
@RequestMapping("/internal/agent")
public class AgentActionController {

    private static final ObjectMapper MAPPER = new ObjectMapper();

    private final AgentAuditRepository repository;
    private final DocEntryService docEntryService;
    private final String internalToken;

    public AgentActionController(AgentAuditRepository repository,
                                 DocEntryService docEntryService,
                                 @Value("${erp.internal-token}") String internalToken) {
        this.repository = repository;
        this.docEntryService = docEntryService;
        this.internalToken = internalToken;
    }

    public record ActionRequest(UUID runId, String actionType, Map<String, Object> payload) {
    }

    public record ActionResponse(long id) {
    }

    @PostMapping("/actions")
    public ActionResponse create(@RequestHeader("X-ERP-Internal-Token") String token,
                                 @RequestBody ActionRequest request) {
        requireToken(token);
        String idempotencyKey = idempotencyKey(request.payload());
        if (idempotencyKey != null) {
            Long existing = repository.findPendingActionByIdempotencyKey(idempotencyKey);
            if (existing != null) {
                return new ActionResponse(existing);
            }
        }
        long id = repository.insertAction(request.runId(), request.actionType(), toJson(request.payload()));
        return new ActionResponse(id);
    }

    private String idempotencyKey(Map<String, Object> payload) {
        if (payload == null) {
            return null;
        }
        Object raw = payload.get("idempotencyKey");
        if (raw == null) {
            return null;
        }
        String key = String.valueOf(raw).trim();
        return key.isEmpty() ? null : key;
    }

    @GetMapping("/actions/{id}")
    public Map<String, Object> get(@PathVariable("id") long id,
                                   @RequestHeader(value = "X-ERP-Internal-Token", required = false) String token) {
        requireToken(token);
        return docEntryService.get(id);
    }

    private void requireToken(String token) {
        if (!internalToken.equals(token)) {
            throw new ResponseStatusException(HttpStatus.FORBIDDEN, "invalid internal token");
        }
    }

    private String toJson(Map<String, Object> payload) {
        if (payload == null) {
            return "{}";
        }
        try {
            return MAPPER.writeValueAsString(payload);
        } catch (JsonProcessingException e) {
            throw new IllegalArgumentException("动作参数无法序列化", e);
        }
    }
}
