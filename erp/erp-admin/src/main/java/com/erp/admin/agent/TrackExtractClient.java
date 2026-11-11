package com.erp.admin.agent;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.MediaType;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;

import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * 转发追踪请求到 agent-svc 的 POST /track。
 * 用户身份与数据范围由 BFF 从 JWT 解析后显式传入，桌面端无法指定。
 */
@Component
public class TrackExtractClient {

    private final RestClient client;
    private final String internalToken;

    public TrackExtractClient(@Value("${erp.agent-svc.base-url}") String baseUrl,
                              @Value("${erp.internal-token}") String internalToken) {
        // 与 EntryExtractClient / AgentChatClient 保持一致：
        // JDK HttpClient 默认带 h2c 升级头并以 chunked 发送请求体，
        // uvicorn 会丢弃这种请求的 body。用 JDK HttpURLConnection 实现，
        // 按 Content-Length 同步发送。
        this.client = RestClient.builder()
                .baseUrl(baseUrl)
                .requestFactory(new SimpleClientHttpRequestFactory())
                .build();
        this.internalToken = internalToken;
    }

    @SuppressWarnings("unchecked")
    public Map<String, Object> track(Long userId, String dataScope, List<Long> deptIds,
                                     String intent, String targetRef) {
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("user_id", userId);
        payload.put("data_scope", dataScope);
        payload.put("dept_ids", deptIds);
        payload.put("intent", intent);
        if (targetRef != null && !targetRef.isBlank()) {
            payload.put("target_ref", targetRef);
        }
        Object body = client.post()
                .uri("/track")
                .header("X-ERP-Internal-Token", internalToken)
                .contentType(MediaType.APPLICATION_JSON)
                .body(payload)
                .retrieve()
                .body(Map.class);
        return body instanceof Map<?, ?> m
                ? new LinkedHashMap<>((Map<String, Object>) m)
                : new HashMap<>();
    }
}
