package com.erp.agent.report;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.http.MediaType;
import org.springframework.test.context.TestPropertySource;
import org.springframework.test.web.servlet.MockMvc;

import java.util.List;
import java.util.Map;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@WebMvcTest(controllers = AgentReportController.class)
@TestPropertySource(properties = "erp.internal-token=test-token")
class AgentReportControllerTest {

    @Autowired
    private MockMvc mockMvc;

    @MockBean
    private JdbcAgentReportRepository repository;

    /**
     * erp-agent-gateway 是库模块，自身没有 @SpringBootApplication，
     * 而 @WebMvcTest 需要一个带组件扫描的 @SpringBootConfiguration 作为测试上下文入口。
     */
    @SpringBootApplication
    static class TestConfiguration {
    }

    @Test
    void shouldRejectWithoutValidToken() throws Exception {
        mockMvc.perform(post("/internal/agent/reports")
                        .header("X-ERP-Internal-Token", "wrong")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{}"))
                .andExpect(status().isForbidden());
    }

    @Test
    void shouldInsertReportAndReportInsertedFlag() throws Exception {
        when(repository.insert(any())).thenReturn(true);
        mockMvc.perform(post("/internal/agent/reports")
                        .header("X-ERP-Internal-Token", "test-token")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {"eventId": "11111111-1111-1111-1111-111111111111",
                                 "eventType": "erp.stock.snapshot", "ruleCode": "R4_SLOW_MOVING",
                                 "finding": "物料 M-0231 连续 3 个月零出库"}
                                """))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.inserted").value(true));
    }

    @Test
    void shouldReturn404ForMissingReport() throws Exception {
        when(repository.findById(99L)).thenReturn(null);
        mockMvc.perform(get("/internal/agent/reports/99")
                        .header("X-ERP-Internal-Token", "test-token"))
                .andExpect(status().isNotFound());
    }

    @Test
    void shouldFilterByRoleOnList() throws Exception {
        when(repository.findRecent(anyString(), anyInt())).thenReturn(List.of(
                Map.of("ruleCode", "R4_SLOW_MOVING", "visibleToRoles", List.of("warehouse_manager"))));
        mockMvc.perform(get("/internal/agent/reports")
                        .header("X-ERP-Internal-Token", "test-token")
                        .param("role", "warehouse_manager"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[0].ruleCode").value("R4_SLOW_MOVING"));
    }
}
