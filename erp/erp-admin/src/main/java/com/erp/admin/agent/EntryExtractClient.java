package com.erp.admin.agent;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.MediaType;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;

import java.io.BufferedReader;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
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

    /**
     * 流式转发录入对话的阶段事件与最终结果，按 SSE 事件边界 flush。
     */
    public void streamChat(Map<String, Object> payload, OutputStream output) {
        client.post()
                .uri("/entry/chat/stream")
                .header("X-ERP-Internal-Token", internalToken)
                .accept(MediaType.TEXT_EVENT_STREAM)
                .contentType(MediaType.APPLICATION_JSON)
                .body(payload)
                .exchange((request, response) -> {
                    if (!response.getStatusCode().is2xxSuccessful()) {
                        throw new IllegalStateException(
                                "agent-svc 流式响应失败: " + response.getStatusCode());
                    }
                    InputStream input = response.getBody();
                    if (input != null) {
                        try (BufferedReader reader = new BufferedReader(
                                new InputStreamReader(input, StandardCharsets.UTF_8))) {
                            String line;
                            while ((line = reader.readLine()) != null) {
                                output.write((line + "\n").getBytes(StandardCharsets.UTF_8));
                                if (line.isEmpty()) {
                                    output.flush();
                                }
                            }
                        }
                    }
                    output.flush();
                    return null;
                });
    }
}
