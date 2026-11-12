package com.erp.admin.agent;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;

import java.util.Map;

/**
 * 供应商风险复核转发客户端。Agent 复核可能调用多次模型，读超时放宽到 120s。
 */
@Component
public class SupplierRiskClient {

    private final RestClient client;
    private final String internalToken;

    public SupplierRiskClient(@Value("${erp.agent-svc.base-url}") String baseUrl,
                              @Value("${erp.internal-token}") String internalToken) {
        SimpleClientHttpRequestFactory factory = new SimpleClientHttpRequestFactory();
        factory.setConnectTimeout(3_000);
        factory.setReadTimeout(120_000);
        this.client = RestClient.builder()
                .baseUrl(baseUrl)
                .requestFactory(factory)
                .build();
        this.internalToken = internalToken;
    }

    @SuppressWarnings("unchecked")
    public Map<String, Object> suppliers(int days, int limit, String role) {
        return client.get()
                .uri("/supplier/risk/suppliers?days={days}&limit={limit}&role={role}",
                        days, limit, role)
                .header("X-ERP-Internal-Token", internalToken)
                .retrieve()
                .body(Map.class);
    }

    @SuppressWarnings("unchecked")
    public Map<String, Object> review(Map<String, Object> payload) {
        return client.post()
                .uri("/supplier/risk/review")
                .header("X-ERP-Internal-Token", internalToken)
                .body(payload)
                .retrieve()
                .body(Map.class);
    }

    @SuppressWarnings("unchecked")
    public Map<String, Object> reviewHighRisk(Map<String, Object> payload) {
        return client.post()
                .uri("/supplier/risk/review-high-risk")
                .header("X-ERP-Internal-Token", internalToken)
                .body(payload)
                .retrieve()
                .body(Map.class);
    }

    @SuppressWarnings("unchecked")
    public Map<String, Object> reports(String role, int limit) {
        return client.get()
                .uri("/supplier/risk/reports?role={role}&limit={limit}", role, limit)
                .header("X-ERP-Internal-Token", internalToken)
                .retrieve()
                .body(Map.class);
    }
}
