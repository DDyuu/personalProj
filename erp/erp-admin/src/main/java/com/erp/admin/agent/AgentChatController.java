package com.erp.admin.agent;

import com.erp.admin.security.DataScopeResolver;
import com.erp.admin.security.LoginUser;
import com.erp.admin.security.UserMapper;
import com.erp.agent.audit.AgentAuditService;
import com.erp.agent.audit.RunContext;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.security.core.Authentication;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

import java.util.HashMap;
import java.util.Map;
import java.util.UUID;

@RestController
@RequestMapping("/api/agent")
public class AgentChatController {

    private static final Logger log = LoggerFactory.getLogger(AgentChatController.class);

    private final AgentChatClient agentChatClient;
    private final DataScopeResolver dataScopeResolver;
    private final UserMapper userMapper;
    private final AgentAuditService auditService;

    public AgentChatController(AgentChatClient agentChatClient,
                               DataScopeResolver dataScopeResolver,
                               UserMapper userMapper,
                               AgentAuditService auditService) {
        this.agentChatClient = agentChatClient;
        this.dataScopeResolver = dataScopeResolver;
        this.userMapper = userMapper;
        this.auditService = auditService;
    }

    public record ChatRequest(String question) {
    }

    @PostMapping(value = "/chat", produces = MediaType.APPLICATION_JSON_VALUE)
    public String chat(@RequestBody ChatRequest request, Authentication authentication) {
        Long userId = (Long) authentication.getPrincipal();
        Map<String, Object> row = userMapper.findById(userId);
        if (row == null) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "用户不存在");
        }

        Long deptId = row.get("dept_id") == null ? null : ((Number) row.get("dept_id")).longValue();
        LoginUser user = dataScopeResolver.resolve(userId,
                String.valueOf(row.get("user_name")),
                String.valueOf(row.get("nick_name")), deptId);

        UUID runId = UUID.randomUUID();
        auditService.startRun(runId, userId, "interactive");

        Map<String, Object> payload = new HashMap<>();
        payload.put("question", request.question());
        payload.put("user_id", userId);
        payload.put("dept_ids", user.deptIds());
        payload.put("data_scope", user.dataScope());

        long started = System.currentTimeMillis();
        try {
            String response = agentChatClient.chat(payload);
            auditService.recordToolCall(
                    new RunContext(runId, userId, "interactive"),
                    1, "query_semantic", Map.of("question", request.question()),
                    (int) (System.currentTimeMillis() - started), true);
            finish(runId, "success");
            return response;
        } catch (RuntimeException e) {
            auditService.recordToolCall(
                    new RunContext(runId, userId, "interactive"),
                    1, "query_semantic", Map.of("question", request.question()),
                    (int) (System.currentTimeMillis() - started), false);
            finish(runId, "failed");
            throw e;
        }
    }

    private void finish(UUID runId, String status) {
        try {
            auditService.finishRun(runId, status);
        } catch (RuntimeException e) {
            log.warn("审计 finishRun 失败 runId={} status={}", runId, status, e);
        }
    }
}
