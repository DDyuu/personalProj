package com.erp.admin.agent;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;

import java.util.Map;

/**
 * 采购助手转发客户端。
 *
 * 与 NL2SQL 客户端同样使用 HttpURLConnection 实现（避免 uvicorn 丢弃 chunked body），
 * 但额外设置读写超时：Agent 可能多步调用工具，必须有上界。
 */
@Component
public class AgentAssistantClient {

    private final RestClient client;
    private final String internalToken;

    public AgentAssistantClient(@Value("${erp.agent-svc.base-url}") String baseUrl,
                                @Value("${erp.internal-token}") String internalToken) {
        SimpleClientHttpRequestFactory factory = new SimpleClientHttpRequestFactory();
        factory.setConnectTimeout(3_000);
        factory.setReadTimeout(90_000);
        this.client = RestClient.builder()
                .baseUrl(baseUrl)
                .requestFactory(factory)
                .build();
        this.internalToken = internalToken;
    }

    public String chat(Map<String, Object> payload) {
        return client.post()
                .uri("/assistant/chat")
                .header("X-ERP-Internal-Token", internalToken)
                .body(payload)
                .retrieve()
                .body(String.class);
    }
}
