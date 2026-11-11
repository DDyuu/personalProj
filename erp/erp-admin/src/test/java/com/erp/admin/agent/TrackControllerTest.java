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
import org.springframework.web.client.ResourceAccessException;

import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.authentication;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@WebMvcTest(controllers = TrackController.class)
@Import({SecurityConfig.class, JwtAuthFilter.class})
@TestPropertySource(properties = {
        "erp.internal-token=test-token",
        "erp.agent-svc.base-url=http://localhost:9999"
})
class TrackControllerTest {

    @Autowired
    private MockMvc mockMvc;

    @MockBean
    private JwtService jwtService;

    @MockBean
    private TrackExtractClient trackExtractClient;

    @MockBean
    private DataScopeResolver dataScopeResolver;

    @MockBean
    private UserMapper userMapper;

    @Test
    void shouldRequireAuthentication() throws Exception {
        mockMvc.perform(post("/api/agent/track")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"intent\":\"PO-0157 卡在哪了\"}"))
                .andExpect(status().isUnauthorized());
    }

    @Test
    void shouldRejectBlankIntent() throws Exception {
        givenCurrentUser();

        mockMvc.perform(post("/api/agent/track")
                        .with(authentication(principal(7L)))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"intent\":\"\"}"))
                .andExpect(status().isBadRequest());
    }

    @Test
    void shouldForwardWithPrincipalScope() throws Exception {
        givenCurrentUser();
        when(trackExtractClient.track(eq(7L), eq("dept"), eq(List.of(2L)),
                eq("PO-0157 卡在哪了"), eq("PO-2024-0157")))
                .thenReturn(Map.of("status", "traced"));

        mockMvc.perform(post("/api/agent/track")
                        .with(authentication(principal(7L)))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"intent\":\"PO-0157 卡在哪了\","
                                + "\"targetRef\":\"PO-2024-0157\"}"))
                .andExpect(status().isOk());
    }

    @Test
    void shouldMapDownstreamExceptionTo422() throws Exception {
        givenCurrentUser();
        when(trackExtractClient.track(any(), any(), any(), any(), any()))
                .thenThrow(new RuntimeException("tool 执行失败"));

        mockMvc.perform(post("/api/agent/track")
                        .with(authentication(principal(7L)))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"intent\":\"PO-0157\"}"))
                .andExpect(status().isUnprocessableEntity());
    }

    @Test
    void shouldMapConnectionExceptionTo502() throws Exception {
        givenCurrentUser();
        when(trackExtractClient.track(any(), any(), any(), any(), any()))
                .thenThrow(new ResourceAccessException("connect timeout"));

        mockMvc.perform(post("/api/agent/track")
                        .with(authentication(principal(7L)))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"intent\":\"PO-0157\"}"))
                .andExpect(status().isBadGateway());
    }

    private void givenCurrentUser() {
        when(userMapper.findById(7L)).thenReturn(Map.of(
                "user_id", 7L, "user_name", "buyer", "nick_name", "采购员", "dept_id", 2L));
        when(dataScopeResolver.resolve(any(), anyString(), anyString(), any()))
                .thenReturn(new LoginUser(7L, "buyer", "采购员", 2L, List.of(2L), "dept"));
    }

    private UsernamePasswordAuthenticationToken principal(Long userId) {
        return new UsernamePasswordAuthenticationToken(userId, "buyer", List.of());
    }
}
