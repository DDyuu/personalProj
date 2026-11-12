package com.erp.admin.agent;

import com.erp.admin.security.DataScopeResolver;
import com.erp.admin.security.JwtAuthFilter;
import com.erp.admin.security.JwtService;
import com.erp.admin.security.LoginUser;
import com.erp.admin.security.SecurityConfig;
import com.erp.admin.security.UserMapper;
import com.erp.agent.audit.AgentAuditService;
import jakarta.servlet.ServletException;
import org.junit.jupiter.api.Test;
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

import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyBoolean;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.authentication;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@WebMvcTest(controllers = AgentChatController.class)
@Import({SecurityConfig.class, JwtAuthFilter.class})
@TestPropertySource(properties = {
        "erp.internal-token=test-token",
        "erp.agent-svc.base-url=http://localhost:9999"
})
class AgentChatControllerTest {

    @Autowired
    private MockMvc mockMvc;

    /**
     * JwtAuthFilter 必须用真实实现：@MockBean 掉它会让 doFilter 不往下传链，
     * 鉴权过滤器整个被跳过，未认证请求会得到 200 而不是 401。
     * 这里只替换依赖的 JwtService，保留“无 token 时放行到鉴权入口”的真实行为。
     */
    @MockBean
    private JwtService jwtService;

    @MockBean
    private AgentChatClient agentChatClient;

    @MockBean
    private DataScopeResolver dataScopeResolver;

    @MockBean
    private UserMapper userMapper;

    @MockBean
    private AgentAuditService agentAuditService;

    @Test
    void shouldRequireAuthentication() throws Exception {
        mockMvc.perform(post("/api/agent/chat")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"question\":\"库存有多少\"}"))
                .andExpect(status().isUnauthorized());
    }

    @Test
    void shouldForwardWithResolvedPrincipal() throws Exception {
        when(userMapper.findById(7L)).thenReturn(Map.of(
                "user_id", 7L, "user_name", "buyer", "nick_name", "采购员", "dept_id", 2L));
        when(dataScopeResolver.resolve(any(), anyString(), anyString(), any()))
                .thenReturn(new LoginUser(7L, "buyer", "采购员", 2L, List.of(1L, 2L), "dept"));
        when(agentChatClient.chat(any())).thenReturn("{\"sql\":\"SELECT 1\"}");

        mockMvc.perform(post("/api/agent/chat")
                        .with(authentication(new UsernamePasswordAuthenticationToken(
                                7L, "buyer", List.of())))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"question\":\"库存有多少\"}"))
                .andExpect(status().isOk())
                .andExpect(content().string("{\"sql\":\"SELECT 1\"}"));

        verify(agentAuditService).startRun(any(), eq(7L), eq("interactive"));
        verify(agentAuditService).finishRun(any(), eq("success"));
        verify(agentAuditService, never()).recordToolCall(any(), anyInt(), anyString(),
                any(), anyInt(), anyBoolean());
    }

    @Test
    void shouldRecordFailedRunWithoutFakeToolCall() throws Exception {
        when(userMapper.findById(7L)).thenReturn(Map.of(
                "user_id", 7L, "user_name", "buyer", "nick_name", "采购员", "dept_id", 2L));
        when(dataScopeResolver.resolve(any(), anyString(), anyString(), any()))
                .thenReturn(new LoginUser(7L, "buyer", "采购员", 2L, List.of(1L, 2L), "dept"));
        when(agentChatClient.chat(any())).thenThrow(new RuntimeException("agent-svc down"));

        assertThrows(ServletException.class, () -> mockMvc.perform(post("/api/agent/chat")
                .with(authentication(new UsernamePasswordAuthenticationToken(
                        7L, "buyer", List.of())))
                .contentType(MediaType.APPLICATION_JSON)
                .content("{\"question\":\"库存有多少\"}")));

        verify(agentAuditService).finishRun(any(), eq("failed"));
        verify(agentAuditService, never()).recordToolCall(any(), anyInt(), anyString(),
                any(), anyInt(), anyBoolean());
    }
}
