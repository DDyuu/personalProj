package com.erp.agent.audit;

import com.erp.agent.entry.DocEntryService;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.http.MediaType;
import org.springframework.test.context.TestPropertySource;
import org.springframework.test.web.servlet.MockMvc;

import java.util.UUID;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.contains;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@WebMvcTest(controllers = AgentActionController.class)
@TestPropertySource(properties = "erp.internal-token=test-token")
class AgentActionControllerTest {

    @Autowired
    private MockMvc mockMvc;

    @MockBean
    private AgentAuditRepository agentAuditRepository;

    @MockBean
    private DocEntryService docEntryService;

    /**
     * erp-agent-gateway 是库模块，自身没有 @SpringBootApplication，
     * 而 @WebMvcTest 需要一个带组件扫描的 @SpringBootConfiguration 作为测试上下文入口。
     */
    @SpringBootApplication
    static class TestConfiguration {
    }

    @Test
    void shouldRejectWithoutValidToken() throws Exception {
        mockMvc.perform(post("/internal/agent/actions")
                        .header("X-ERP-Internal-Token", "wrong")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"runId\":\"" + UUID.randomUUID() + "\","
                                + "\"actionType\":\"create_receipt_draft\","
                                + "\"payload\":{\"po\":\"PO-1\"}}"))
                .andExpect(status().isForbidden());

        verify(agentAuditRepository, never()).insertAction(any(), any(), any());
    }

    @Test
    void shouldPersistPendingActionWithValidToken() throws Exception {
        when(agentAuditRepository.insertAction(any(), eq("create_receipt_draft"), contains("PO-1")))
                .thenReturn(42L);

        mockMvc.perform(post("/internal/agent/actions")
                        .header("X-ERP-Internal-Token", "test-token")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"runId\":\"" + UUID.randomUUID() + "\","
                                + "\"actionType\":\"create_receipt_draft\","
                                + "\"payload\":{\"po\":\"PO-1\"}}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.id").value(42));

        verify(agentAuditRepository).insertAction(any(), eq("create_receipt_draft"), contains("PO-1"));
    }

    @Test
    void shouldReturnExistingActionForSameIdempotencyKey() throws Exception {
        when(agentAuditRepository.findPendingActionByIdempotencyKey("key-1")).thenReturn(99L);

        mockMvc.perform(post("/internal/agent/actions")
                        .header("X-ERP-Internal-Token", "test-token")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"runId\":\"" + UUID.randomUUID() + "\","
                                + "\"actionType\":\"create_receipt_draft\","
                                + "\"payload\":{\"idempotencyKey\":\"key-1\"}}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.id").value(99));

        verify(agentAuditRepository, never()).insertAction(any(), any(), any());
    }
}
