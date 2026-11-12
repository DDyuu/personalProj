package com.erp.agent.audit;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.context.annotation.Import;
import org.springframework.http.MediaType;
import org.springframework.test.context.TestPropertySource;
import org.springframework.test.web.servlet.MockMvc;

import java.util.UUID;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyBoolean;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@WebMvcTest(controllers = AgentAuditController.class)
@Import(AgentAuditConfiguration.class)
@TestPropertySource(properties = "erp.internal-token=test-token")
class AgentAuditControllerTest {

    @Autowired
    private MockMvc mockMvc;

    @MockBean
    private AgentAuditService auditService;

    @MockBean
    private AgentAuditRepository agentAuditRepository;

    @MockBean
    private ToolRiskRegistry toolRiskRegistry;

    /**
     * erp-agent-gateway 是库模块，自身没有 @SpringBootApplication，
     * 而 @WebMvcTest 需要一个带组件扫描的 @SpringBootConfiguration 作为测试上下文入口。
     */
    @SpringBootApplication
    static class TestConfiguration {
    }

    @Test
    void shouldRejectWithoutValidToken() throws Exception {
        mockMvc.perform(post("/internal/agent/runs")
                        .header("X-ERP-Internal-Token", "wrong")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"runId\":\"" + UUID.randomUUID() + "\",\"userId\":1,\"mode\":\"interactive\"}"))
                .andExpect(status().isForbidden());

        verify(auditService, never()).startRun(any(), any(), anyString());
    }

    @Test
    void shouldAcceptWithValidToken() throws Exception {
        mockMvc.perform(post("/internal/agent/runs")
                        .header("X-ERP-Internal-Token", "test-token")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"runId\":\"" + UUID.randomUUID() + "\",\"userId\":1,\"mode\":\"interactive\"}"))
                .andExpect(status().isNoContent());
    }

    @Test
    void shouldForwardFinishRun() throws Exception {
        mockMvc.perform(post("/internal/agent/runs/finish")
                        .header("X-ERP-Internal-Token", "test-token")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"runId\":\"" + UUID.randomUUID()
                                + "\",\"status\":\"success\"}"))
                .andExpect(status().isNoContent());

        verify(auditService).finishRun(any(), eq("success"));
    }

    @Test
    void shouldForwardToolCall() throws Exception {
        mockMvc.perform(post("/internal/agent/tool-calls")
                        .header("X-ERP-Internal-Token", "test-token")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"runId\":\"" + UUID.randomUUID() + "\",\"userId\":1,"
                                + "\"mode\":\"interactive\",\"seq\":1,\"toolName\":\"query_semantic\","
                                + "\"args\":{},\"durationMs\":12,\"ok\":true}"))
                .andExpect(status().isNoContent());

        verify(auditService).recordToolCall(any(), anyInt(), anyString(), any(), anyInt(), anyBoolean());
    }
}
