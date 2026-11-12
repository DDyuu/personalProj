package com.erp.admin.agent;

import com.erp.admin.security.DataScopeResolver;
import com.erp.admin.security.JwtAuthFilter;
import com.erp.admin.security.JwtService;
import com.erp.admin.security.LoginUser;
import com.erp.admin.security.SecurityConfig;
import com.erp.admin.security.UserMapper;
import com.erp.agent.audit.AgentAuditService;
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
import org.springframework.test.web.servlet.MvcResult;

import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.hamcrest.Matchers.containsString;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.doAnswer;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.authentication;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.asyncDispatch;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.request;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@WebMvcTest(controllers = AgentAssistantController.class)
@Import({SecurityConfig.class, JwtAuthFilter.class})
@TestPropertySource(properties = {
        "erp.internal-token=test-token",
        "erp.agent-svc.base-url=http://localhost:9999"
})
class AgentAssistantControllerTest {

    @Autowired
    private MockMvc mockMvc;

    @MockBean
    private JwtService jwtService;

    @MockBean
    private AgentAssistantClient agentAssistantClient;

    @MockBean
    private DataScopeResolver dataScopeResolver;

    @MockBean
    private UserMapper userMapper;

    @MockBean
    private AgentAuditService agentAuditService;

    @Test
    void shouldRequireAuthentication() throws Exception {
        mockMvc.perform(post("/api/agent/assistant")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"question\":\"PO-1 到货了吗\"}"))
                .andExpect(status().isUnauthorized());
    }

    @Test
    void shouldForwardRolesAndRunIdWithoutFakeToolCall() throws Exception {
        when(userMapper.findById(7L)).thenReturn(Map.of(
                "user_id", 7L, "user_name", "buyer", "nick_name", "采购员", "dept_id", 2L));
        when(dataScopeResolver.resolve(any(), anyString(), anyString(), any()))
                .thenReturn(new LoginUser(7L, "buyer", "采购员", 2L, List.of(1L, 2L), "dept"));
        when(userMapper.findRoleKeys(7L)).thenReturn(List.of("buyer"));
        when(agentAssistantClient.chat(any())).thenReturn("{\"answer\":\"ok\"}");

        mockMvc.perform(post("/api/agent/assistant")
                        .with(authentication(new UsernamePasswordAuthenticationToken(
                                7L, "buyer", List.of())))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"question\":\"PO-1 到货了吗\","
                                + "\"history\":[{\"role\":\"user\",\"content\":\"上一轮\"}]}"))
                .andExpect(status().isOk())
                .andExpect(content().string("{\"answer\":\"ok\"}"));

        ArgumentCaptor<Map<String, Object>> payload =
                ArgumentCaptor.forClass(Map.class);
        verify(agentAssistantClient).chat(payload.capture());
        assertThat(payload.getValue().get("roles")).isEqualTo(List.of("buyer"));
        assertThat(payload.getValue().get("user_id")).isEqualTo(7L);
        assertThat(payload.getValue().get("run_id")).isNotNull();
        assertThat(payload.getValue().get("history")).isNotNull();

        verify(agentAuditService).startRun(any(), eq(7L), eq("interactive"));
        verify(agentAuditService).finishRun(any(), eq("success"));
        verify(agentAuditService, never()).recordToolCall(any(), any(Integer.class),
                anyString(), any(), any(Integer.class), any(Boolean.class));
    }

    @Test
    void shouldRejectBlankQuestion() throws Exception {
        mockMvc.perform(post("/api/agent/assistant")
                        .with(authentication(new UsernamePasswordAuthenticationToken(
                                7L, "buyer", List.of())))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"question\":\"  \"}"))
                .andExpect(status().isBadRequest());

        verify(agentAuditService, never()).startRun(any(), any(), anyString());
        verify(agentAssistantClient, never()).chat(any());
    }

    @Test
    void shouldMapDownstreamFailureTo422() throws Exception {
        when(userMapper.findById(7L)).thenReturn(Map.of(
                "user_id", 7L, "user_name", "buyer", "nick_name", "采购员", "dept_id", 2L));
        when(dataScopeResolver.resolve(any(), anyString(), anyString(), any()))
                .thenReturn(new LoginUser(7L, "buyer", "采购员", 2L, List.of(2L), "dept"));
        when(userMapper.findRoleKeys(7L)).thenReturn(List.of("buyer"));
        when(agentAssistantClient.chat(any()))
                .thenThrow(new IllegalStateException("boom"));

        mockMvc.perform(post("/api/agent/assistant")
                        .with(authentication(new UsernamePasswordAuthenticationToken(
                                7L, "buyer", List.of())))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"question\":\"PO-1 到货了吗\"}"))
                .andExpect(status().isUnprocessableEntity());

        verify(agentAuditService).finishRun(any(), eq("failed"));
    }

    @Test
    void shouldStreamAssistantEvents() throws Exception {
        when(userMapper.findById(7L)).thenReturn(Map.of(
                "user_id", 7L, "user_name", "buyer", "nick_name", "采购员", "dept_id", 2L));
        when(dataScopeResolver.resolve(any(), anyString(), anyString(), any()))
                .thenReturn(new LoginUser(7L, "buyer", "采购员", 2L, List.of(2L), "dept"));
        when(userMapper.findRoleKeys(7L)).thenReturn(List.of("buyer"));
        doAnswer(invocation -> {
            OutputStream output = invocation.getArgument(1);
            output.write(("event: token\ndata: {\"text\":\"你好\"}\n\n"
                    + "event: done\ndata: {\"status\":\"ok\"}\n\n")
                    .getBytes(StandardCharsets.UTF_8));
            return null;
        }).when(agentAssistantClient).streamChat(any(), any());

        MvcResult result = mockMvc.perform(post("/api/agent/assistant/stream")
                        .with(authentication(new UsernamePasswordAuthenticationToken(
                                7L, "buyer", List.of())))
                        .contentType(MediaType.APPLICATION_JSON)
                        .accept(MediaType.TEXT_EVENT_STREAM)
                        .content("{\"question\":\"PO-1 到货了吗\"}"))
                .andExpect(request().asyncStarted())
                .andReturn();

        mockMvc.perform(asyncDispatch(result))
                .andExpect(status().isOk())
                .andExpect(content().contentTypeCompatibleWith(MediaType.TEXT_EVENT_STREAM))
                .andExpect(content().string(containsString("event: token")))
                .andExpect(content().string(containsString("event: done")));

        verify(agentAuditService).startRun(any(), eq(7L), eq("interactive"));
        // 流式 run 的 finishRun 由 agent-svc 负责，BFF 不重复收尾。
        verify(agentAuditService, never()).finishRun(any(), anyString());
    }
}
