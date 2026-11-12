package com.erp.admin.agent;

import com.erp.admin.security.DataScopeResolver;
import com.erp.admin.security.LoginUser;
import com.erp.admin.security.UserMapper;
import com.erp.agent.audit.AgentAuditService;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.Authentication;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.client.ResourceAccessException;
import org.springframework.web.client.RestClientResponseException;
import org.springframework.web.server.ResponseStatusException;
import org.springframework.web.servlet.mvc.method.annotation.StreamingResponseBody;

import java.io.IOException;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;

/**
 * 采购助手入口。
 *
 * 与 NL2SQL 的区别：这里只创建 run，不补记伪造的 tool_call；
 * 真实工具调用由 Python 侧在同一个 run_id 下按 seq 写入。
 */
@RestController
@RequestMapping("/api/agent/assistant")
public class AgentAssistantController {

    private static final Logger log = LoggerFactory.getLogger(AgentAssistantController.class);

    public record ChatMessage(String role, String content) {
    }

    public record AssistantRequest(String question, List<ChatMessage> history) {
    }

    private final AgentAssistantClient client;
    private final DataScopeResolver dataScopeResolver;
    private final UserMapper userMapper;
    private final AgentAuditService auditService;

    public AgentAssistantController(AgentAssistantClient client,
                                    DataScopeResolver dataScopeResolver,
                                    UserMapper userMapper,
                                    AgentAuditService auditService) {
        this.client = client;
        this.dataScopeResolver = dataScopeResolver;
        this.userMapper = userMapper;
        this.auditService = auditService;
    }

    @PostMapping(value = "", produces = MediaType.APPLICATION_JSON_VALUE)
    public String chat(@RequestBody AssistantRequest request, Authentication authentication) {
        if (request.question() == null || request.question().isBlank()) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "question 不能为空");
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
        List<String> roles = userMapper.findRoleKeys(userId);

        UUID runId = UUID.randomUUID();
        auditService.startRun(runId, userId, "interactive");

        Map<String, Object> payload = new HashMap<>();
        payload.put("run_id", runId.toString());
        payload.put("question", request.question());
        payload.put("history", request.history() == null ? List.of() : request.history());
        payload.put("user_id", userId);
        payload.put("user_name", user.userName());
        payload.put("dept_ids", user.deptIds());
        payload.put("data_scope", user.dataScope());
        payload.put("roles", roles);

        try {
            String body = client.chat(payload);
            finish(runId, "success");
            return body;
        } catch (ResourceAccessException e) {
            finish(runId, "failed");
            throw new ResponseStatusException(HttpStatus.BAD_GATEWAY,
                    "agent-svc 连接失败：" + e.getMessage());
        } catch (RestClientResponseException e) {
            finish(runId, "failed");
            HttpStatus status = e.getStatusCode().value() == 504
                    ? HttpStatus.GATEWAY_TIMEOUT : HttpStatus.UNPROCESSABLE_ENTITY;
            throw new ResponseStatusException(status, e.getResponseBodyAsString());
        } catch (RuntimeException e) {
            finish(runId, "failed");
            throw new ResponseStatusException(HttpStatus.UNPROCESSABLE_ENTITY,
                    "采购助手执行失败：" + e.getMessage());
        }
    }

    private void finish(UUID runId, String status) {
        try {
            auditService.finishRun(runId, status);
        } catch (RuntimeException e) {
            log.warn("审计 finishRun 失败 runId={} status={}", runId, status, e);
        }
    }

    /**
     * SSE 流式入口：agent-svc 负责推 token，BFF 只做转发。
     * 流式 run 的 finishRun 由 agent-svc 在流结束时统一收尾。
     */
    @PostMapping(value = "/stream", produces = MediaType.TEXT_EVENT_STREAM_VALUE)
    public ResponseEntity<StreamingResponseBody> stream(
            @RequestBody AssistantRequest request, Authentication authentication) {
        if (request.question() == null || request.question().isBlank()) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "question 不能为空");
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
        List<String> roles = userMapper.findRoleKeys(userId);

        UUID runId = UUID.randomUUID();
        auditService.startRun(runId, userId, "interactive");

        Map<String, Object> payload = new HashMap<>();
        payload.put("run_id", runId.toString());
        payload.put("question", request.question());
        payload.put("history", request.history() == null ? List.of() : request.history());
        payload.put("user_id", userId);
        payload.put("user_name", user.userName());
        payload.put("dept_ids", user.deptIds());
        payload.put("data_scope", user.dataScope());
        payload.put("roles", roles);

        StreamingResponseBody body = outputStream -> {
            try {
                client.streamChat(payload, outputStream);
            } catch (RuntimeException e) {
                log.warn("助手流式转发失败 runId={}", runId, e);
                writeSseError(outputStream, "助手流式响应中断");
                finish(runId, "failed");
            }
        };

        return ResponseEntity.ok()
                .contentType(MediaType.TEXT_EVENT_STREAM)
                .header("Cache-Control", "no-cache")
                .header("X-Accel-Buffering", "no")
                .body(body);
    }

    private void writeSseError(OutputStream outputStream, String message) {
        try {
            String data = "event: error\ndata: {\"message\":\""
                    + message.replace("\"", "'") + "\"}\n\n";
            outputStream.write(data.getBytes(StandardCharsets.UTF_8));
            outputStream.flush();
        } catch (IOException ignored) {
            // 客户端已断开时无需再处理
        }
    }
}
