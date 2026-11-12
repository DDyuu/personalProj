package com.erp.admin.agent;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.MediaType;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;

import java.util.Map;

@Component
public class EntryExtractClient {

    private final RestClient client;
    private final String internalToken;

    public EntryExtractClient(@Value("${erp.agent-svc.base-url}") String baseUrl,
                              @Value("${erp.internal-token}") String internalToken) {
        // 与 AgentChatClient 保持一致：JDK HttpClient 默认带 h2c 升级头并以 chunked 发送请求体，
        // uvicorn 会丢弃这种请求的 body。用 JDK HttpURLConnection 实现，按 Content-Length 同步发送。
        this.client = RestClient.builder()
                .baseUrl(baseUrl)
                .requestFactory(new SimpleClientHttpRequestFactory())
                .build();
        this.internalToken = internalToken;
    }

    @SuppressWarnings("unchecked")
    public Map<String, Object> extract(Map<String, Object> payload) {
        return client.post()
                .uri("/entry/extract")
                .header("X-ERP-Internal-Token", internalToken)
                .contentType(MediaType.APPLICATION_JSON)
                .body(payload)
                .retrieve()
                .body(Map.class);
    }

    @SuppressWarnings("unchecked")
    public Map<String, Object> chat(Map<String, Object> payload) {
        return client.post()
                .uri("/entry/chat")
                .header("X-ERP-Internal-Token", internalToken)
                .contentType(MediaType.APPLICATION_JSON)
                .body(payload)
                .retrieve()
                .body(Map.class);
    }
}
