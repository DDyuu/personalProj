package com.erp.agent.audit;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.HexFormat;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;

/**
 * Agent 审计入口。风险等级由 ToolRiskRegistry 在服务端推导，不接受调用方传入，
 * 因此调用方无法给写操作伪造成 READ。WRITE 级调用一律拒绝执行，必须转成待确认动作。
 */
public class AgentAuditService {

    private static final ObjectMapper MAPPER = new ObjectMapper();
    private static final Set<String> FINISH_STATUSES =
            Set.of("success", "failed", "interrupted");

    private final AgentAuditRepository repository;
    private final ToolRiskRegistry riskRegistry;

    public AgentAuditService(AgentAuditRepository repository) {
        this(repository, new ToolRiskRegistry());
    }

    public AgentAuditService(AgentAuditRepository repository, ToolRiskRegistry riskRegistry) {
        this.repository = repository;
        this.riskRegistry = riskRegistry;
    }

    public void startRun(UUID runId, Long userId, String mode) {
        repository.insertRun(runId, userId, mode);
    }

    public void finishRun(UUID runId, String status) {
        if (!FINISH_STATUSES.contains(status)) {
            throw new IllegalArgumentException("非法 run 状态：" + status);
        }
        repository.finishRun(runId, status);
    }

    public void recordToolCall(RunContext context,
                               int seq,
                               String toolName,
                               Map<String, Object> args,
                               int durationMs,
                               boolean ok) {
        RiskLevel risk = riskRegistry.resolve(toolName);
        if (risk == RiskLevel.WRITE) {
            throw new IllegalArgumentException("WRITE 必须走待确认动作，不得直接记录为已执行");
        }
        String argsJson = toJson(args);
        repository.insertToolCall(new ToolCallRecord(
                context, seq, toolName, argsJson, digest(argsJson), risk, durationMs, ok));
    }

    public List<Map<String, Object>> findRuns(Long userId, int limit) {
        return repository.findRuns(userId, limit);
    }

    public RiskLevel resolveRisk(String toolName) {
        return riskRegistry.resolve(toolName);
    }

    public String digest(String raw) {
        try {
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            return HexFormat.of().formatHex(md.digest(raw.getBytes(StandardCharsets.UTF_8)));
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException("SHA-256 不可用", e);
        }
    }

    private String toJson(Map<String, Object> args) {
        try {
            return MAPPER.writeValueAsString(args);
        } catch (JsonProcessingException e) {
            throw new IllegalArgumentException("工具参数无法序列化", e);
        }
    }
}
