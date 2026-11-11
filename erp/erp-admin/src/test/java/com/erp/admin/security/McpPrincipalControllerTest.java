package com.erp.admin.security;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.context.annotation.Import;
import org.springframework.http.MediaType;
import org.springframework.test.context.TestPropertySource;
import org.springframework.test.web.servlet.MockMvc;

import java.util.List;
import java.util.Map;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@WebMvcTest(controllers = McpPrincipalController.class)
@Import({SecurityConfig.class, JwtAuthFilter.class})
@TestPropertySource(properties = "erp.internal-token=test-token")
class McpPrincipalControllerTest {

    @Autowired
    private MockMvc mockMvc;

    @MockBean
    private JwtService jwtService;

    @MockBean
    private ApiKeyMapper apiKeyMapper;

    @MockBean
    private DataScopeResolver dataScopeResolver;

    @Test
    void rejectsInvalidInternalToken() throws Exception {
        mockMvc.perform(post("/internal/agent/mcp-principal")
                        .header("X-ERP-Internal-Token", "wrong")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"apiKey\":\"erp_demo_buyer_key_0001\"}"))
                .andExpect(status().isForbidden());

        verify(apiKeyMapper, never()).findActiveByHash(anyString());
    }

    @Test
    void rejectsUnknownKey() throws Exception {
        when(apiKeyMapper.findActiveByHash(anyString())).thenReturn(null);

        mockMvc.perform(post("/internal/agent/mcp-principal")
                        .header("X-ERP-Internal-Token", "test-token")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"apiKey\":\"erp_not_exist\"}"))
                .andExpect(status().isUnauthorized());
    }

    @Test
    void returnsResolvedPrincipal() throws Exception {
        when(apiKeyMapper.findActiveByHash(anyString())).thenReturn(Map.of(
                "user_id", 2L, "user_name", "buyer", "nick_name", "采购员", "dept_id", 2L));
        when(dataScopeResolver.resolve(eq(2L), anyString(), anyString(), any()))
                .thenReturn(new LoginUser(2L, "buyer", "采购员", 2L, List.of(1L, 2L), "dept"));

        mockMvc.perform(post("/internal/agent/mcp-principal")
                        .header("X-ERP-Internal-Token", "test-token")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"apiKey\":\"erp_demo_buyer_key_0001\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.userId").value(2))
                .andExpect(jsonPath("$.userName").value("buyer"))
                .andExpect(jsonPath("$.dataScope").value("dept"))
                .andExpect(jsonPath("$.deptIds[0]").value(1))
                .andExpect(jsonPath("$.deptIds[1]").value(2));

        verify(apiKeyMapper).touch(anyString());
    }
}
