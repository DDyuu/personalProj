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

    /**
     * 流式转发 agent-svc 的 SSE 响应，不把整个回答读进内存。
     */
    public void streamChat(Map<String, Object> payload, OutputStream output) {
        client.post()
                .uri("/assistant/chat/stream")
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
                        // 按 SSE 行转发，每个空行（事件边界）立即 flush。
                        // 直接 transferTo 会被 Servlet 缓冲成整块，前端只能等最后才收到。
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
