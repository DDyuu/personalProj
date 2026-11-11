package com.erp.admin.agent;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;

import java.util.Map;

@Component
public class AgentChatClient {

    private final RestClient client;
    private final String internalToken;

    public AgentChatClient(@Value("${erp.agent-svc.base-url}") String baseUrl,
                           @Value("${erp.internal-token}") String internalToken) {
        // JDK HttpClient 默认带 h2c 升级头并以 chunked 发送请求体，uvicorn 会丢弃这种请求的 body，
        // 导致下游收到空 JSON。用 JDK HttpURLConnection 实现，按 Content-Length 同步发送。
        this.client = RestClient.builder()
                .baseUrl(baseUrl)
                .requestFactory(new SimpleClientHttpRequestFactory())
                .build();
        this.internalToken = internalToken;
    }

    public String chat(Map<String, Object> payload) {
        return client.post()
                .uri("/chat")
                .header("X-ERP-Internal-Token", internalToken)
                .body(payload)
                .retrieve()
                .body(String.class);
    }
}
