package com.erp.agent.report;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

import java.util.List;
import java.util.Map;

/**
 * 归因报告的落库与查询。写入方只有 agent-svc（mode=scheduled 巡检）；
 * 查询按角色过滤，empty visible_to_roles 表示全员可见。
 */
@RestController
@RequestMapping("/internal/agent/reports")
public class AgentReportController {

    private final JdbcAgentReportRepository repository;
    private final String internalToken;

    public AgentReportController(JdbcAgentReportRepository repository,
                                 @Value("${erp.internal-token}") String internalToken) {
        this.repository = repository;
        this.internalToken = internalToken;
    }

    @PostMapping
    @ResponseStatus(HttpStatus.CREATED)
    public Map<String, Object> create(@RequestHeader("X-ERP-Internal-Token") String token,
                                      @RequestBody Map<String, Object> report) {
        requireToken(token);
        boolean inserted = repository.insert(report);
        return Map.of("inserted", inserted);
    }

    @GetMapping("/{id}")
    public Map<String, Object> get(@RequestHeader("X-ERP-Internal-Token") String token,
                                   @PathVariable("id") long id) {
        requireToken(token);
        Map<String, Object> report = repository.findById(id);
        if (report == null) {
            throw new ResponseStatusException(HttpStatus.NOT_FOUND, "report not found");
        }
        return report;
    }

    @GetMapping
    public List<Map<String, Object>> list(@RequestHeader("X-ERP-Internal-Token") String token,
                                          @RequestParam(value = "role", defaultValue = "all") String role,
                                          @RequestParam(value = "limit", defaultValue = "20") int limit) {
        requireToken(token);
        if ("all".equals(role)) {
            return repository.findRecent("__none__", limit).stream()
                    .filter(r -> List.of().equals(r.get("visibleToRoles")))
                    .toList();
        }
        return repository.findRecent(role, limit);
    }

    private void requireToken(String token) {
        if (!internalToken.equals(token)) {
            throw new ResponseStatusException(HttpStatus.FORBIDDEN, "invalid internal token");
        }
    }
}
