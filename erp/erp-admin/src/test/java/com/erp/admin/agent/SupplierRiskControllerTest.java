package com.erp.admin.agent;

import com.erp.admin.security.DataScopeResolver;
import com.erp.admin.security.JwtAuthFilter;
import com.erp.admin.security.JwtService;
import com.erp.admin.security.LoginUser;
import com.erp.admin.security.SecurityConfig;
import com.erp.admin.security.UserMapper;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.context.annotation.Import;
import org.springframework.http.MediaType;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.test.context.TestPropertySource;
import org.springframework.test.web.servlet.MockMvc;

import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.authentication;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@WebMvcTest(controllers = SupplierRiskController.class)
@Import({SecurityConfig.class, JwtAuthFilter.class})
@TestPropertySource(properties = {
        "erp.internal-token=test-token",
        "erp.agent-svc.base-url=http://localhost:9999"
})
class SupplierRiskControllerTest {

    @Autowired
    private MockMvc mockMvc;

    @MockBean
    private JwtService jwtService;

    @MockBean
    private SupplierRiskClient supplierRiskClient;

    @MockBean
    private DataScopeResolver dataScopeResolver;

    @MockBean
    private UserMapper userMapper;

    private UsernamePasswordAuthenticationToken auth() {
        return new UsernamePasswordAuthenticationToken(7L, "admin", List.of());
    }

    private void stubUser(String scope) {
        when(userMapper.findById(7L)).thenReturn(Map.of(
                "user_id", 7L, "user_name", "admin", "nick_name", "管理员", "dept_id", 1L));
        when(dataScopeResolver.resolve(any(), anyString(), anyString(), any()))
                .thenReturn(new LoginUser(7L, "admin", "管理员", 1L,
                        "all".equals(scope) ? null : List.of(1L), scope));
        when(userMapper.findRoleKeys(7L)).thenReturn(List.of("admin"));
    }

    @Test
    void shouldRequireAuthentication() throws Exception {
        mockMvc.perform(get("/api/agent/supplier-risk/suppliers"))
                .andExpect(status().isUnauthorized());
    }

    @Test
    void shouldRejectDeptScope() throws Exception {
        stubUser("dept");

        mockMvc.perform(get("/api/agent/supplier-risk/suppliers")
                        .with(authentication(auth())))
                .andExpect(status().isForbidden());

        verify(supplierRiskClient, never()).suppliers(anyInt(), anyInt(), anyString());
    }

    @Test
    void shouldForwardSupplierListForAllScope() throws Exception {
        stubUser("all");
        when(supplierRiskClient.suppliers(180, 50, "admin"))
                .thenReturn(Map.of("suppliers", List.of()));

        mockMvc.perform(get("/api/agent/supplier-risk/suppliers")
                        .with(authentication(auth())))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.suppliers").isArray());
    }

    @Test
    void shouldForwardReviewWithServerPrincipal() throws Exception {
        stubUser("all");
        when(supplierRiskClient.review(any())).thenReturn(Map.of("report", Map.of()));

        mockMvc.perform(post("/api/agent/supplier-risk/review")
                        .with(authentication(auth()))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"supplierCode\":\"S-001\",\"periodDays\":90}"))
                .andExpect(status().isOk());

        ArgumentCaptor<Map<String, Object>> payload = ArgumentCaptor.forClass(Map.class);
        verify(supplierRiskClient).review(payload.capture());
        assertThat(payload.getValue().get("supplier_code")).isEqualTo("S-001");
        assertThat(payload.getValue().get("period_days")).isEqualTo(90);
        assertThat(payload.getValue().get("user_id")).isEqualTo(7L);
        assertThat(payload.getValue().get("roles")).isEqualTo(List.of("admin"));
        assertThat(payload.getValue().get("force")).isEqualTo(false);
    }

    @Test
    void shouldForwardForceReview() throws Exception {
        stubUser("all");
        when(supplierRiskClient.review(any())).thenReturn(Map.of("report", Map.of()));

        mockMvc.perform(post("/api/agent/supplier-risk/review")
                        .with(authentication(auth()))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"supplierCode\":\"S-001\",\"force\":true}"))
                .andExpect(status().isOk());

        ArgumentCaptor<Map<String, Object>> payload = ArgumentCaptor.forClass(Map.class);
        verify(supplierRiskClient).review(payload.capture());
        assertThat(payload.getValue().get("force")).isEqualTo(true);
    }

    @Test
    void shouldForwardBatchReview() throws Exception {
        stubUser("all");
        when(supplierRiskClient.reviewHighRisk(any()))
                .thenReturn(Map.of("count", 0, "reviewed", 0, "failed", 0));

        mockMvc.perform(post("/api/agent/supplier-risk/review-high-risk")
                        .with(authentication(auth()))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"periodDays\":90,\"limit\":3,"
                                + "\"minLevel\":\"warn\",\"force\":true}"))
                .andExpect(status().isOk());

        ArgumentCaptor<Map<String, Object>> payload = ArgumentCaptor.forClass(Map.class);
        verify(supplierRiskClient).reviewHighRisk(payload.capture());
        assertThat(payload.getValue().get("period_days")).isEqualTo(90);
        assertThat(payload.getValue().get("limit")).isEqualTo(3);
        assertThat(payload.getValue().get("min_level")).isEqualTo("warn");
        assertThat(payload.getValue().get("force")).isEqualTo(true);
        assertThat(payload.getValue().get("user_id")).isEqualTo(7L);
    }

    @Test
    void shouldQueryReportsByAdminRole() throws Exception {
        stubUser("all");
        when(supplierRiskClient.reports("admin", 20)).thenReturn(Map.of("reports", List.of()));

        mockMvc.perform(get("/api/agent/supplier-risk/reports")
                        .with(authentication(auth())))
                .andExpect(status().isOk());

        verify(supplierRiskClient).reports(eq("admin"), eq(20));
    }

    @Test
    void shouldMapDownstreamFailureTo422() throws Exception {
        stubUser("all");
        when(supplierRiskClient.suppliers(anyInt(), anyInt(), anyString()))
                .thenThrow(new IllegalStateException("boom"));

        mockMvc.perform(get("/api/agent/supplier-risk/suppliers")
                        .with(authentication(auth())))
                .andExpect(status().isUnprocessableEntity());
    }
}
