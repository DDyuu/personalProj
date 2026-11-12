package com.erp.agent.audit;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

import java.util.List;
import java.util.Map;
import java.util.UUID;

/**
 * 内部审计接口，仅供 agent-svc 调用。Python 服务不持有业务库写权限，
 * 审计必须经由这里落库，保证「写通道只有 Java」这条约束不被打破。
 */
@RestController
@RequestMapping("/internal/agent")
public class AgentAuditController {

    private final AgentAuditService auditService;
    private final String internalToken;

    public AgentAuditController(AgentAuditService auditService,
                                @Value("${erp.internal-token}") String internalToken) {
        this.auditService = auditService;
        this.internalToken = internalToken;
    }

    public record StartRunRequest(UUID runId, Long userId, String mode) {
    }

    public record FinishRunRequest(UUID runId, String status) {
    }

    public record ToolCallRequest(UUID runId,
                                  Long userId,
                                  String mode,
                                  int seq,
                                  String toolName,
                                  Map<String, Object> args,
                                  int durationMs,
                                  boolean ok) {
    }

    @PostMapping("/runs")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    public void startRun(@RequestHeader("X-ERP-Internal-Token") String token,
                         @RequestBody StartRunRequest request) {
        requireToken(token);
        auditService.startRun(request.runId(), request.userId(), request.mode());
    }

    @PostMapping("/runs/finish")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    public void finishRun(@RequestHeader("X-ERP-Internal-Token") String token,
                          @RequestBody FinishRunRequest request) {
        requireToken(token);
        auditService.finishRun(request.runId(), request.status());
    }

    @PostMapping("/tool-calls")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    public void recordToolCall(@RequestHeader("X-ERP-Internal-Token") String token,
                               @RequestBody ToolCallRequest request) {
        requireToken(token);
        auditService.recordToolCall(
                new RunContext(request.runId(), request.userId(), request.mode()),
                request.seq(),
                request.toolName(),
                request.args(),
                request.durationMs(),
                request.ok());
    }

    @GetMapping("/runs")
    public List<Map<String, Object>> runs(@RequestHeader("X-ERP-Internal-Token") String token,
                                          @RequestParam("userId") Long userId,
                                          @RequestParam(value = "limit", defaultValue = "20") int limit) {
        requireToken(token);
        return auditService.findRuns(userId, Math.min(limit, 100));
    }

    private void requireToken(String token) {
        if (!internalToken.equals(token)) {
            throw new ResponseStatusException(HttpStatus.FORBIDDEN, "invalid internal token");
        }
    }
}
