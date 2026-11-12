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
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.authentication;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@WebMvcTest(controllers = EntryChatController.class)
@Import({SecurityConfig.class, JwtAuthFilter.class})
@TestPropertySource(properties = {
        "erp.internal-token=test-token",
        "erp.agent-svc.base-url=http://localhost:9999"
})
class EntryChatControllerTest {

    @Autowired
    private MockMvc mockMvc;

    @MockBean
    private JwtService jwtService;

    @MockBean
    private EntryExtractClient entryExtractClient;

    @MockBean
    private DataScopeResolver dataScopeResolver;

    @MockBean
    private UserMapper userMapper;

    private void stubUser() {
        when(userMapper.findById(7L)).thenReturn(Map.of(
                "user_id", 7L, "user_name", "buyer", "nick_name", "采购员", "dept_id", 2L));
        when(dataScopeResolver.resolve(any(), anyString(), anyString(), any()))
                .thenReturn(new LoginUser(7L, "buyer", "采购员", 2L, List.of(1L, 2L), "dept"));
    }

    private UsernamePasswordAuthenticationToken auth() {
        return new UsernamePasswordAuthenticationToken(7L, "buyer", List.of());
    }

    @Test
    void shouldRequireAuthentication() throws Exception {
        mockMvc.perform(post("/api/agent/entry/chat")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"action\":\"start\"}"))
                .andExpect(status().isUnauthorized());
    }

    @Test
    void shouldForwardStartWithServerPrincipal() throws Exception {
        stubUser();
        when(entryExtractClient.chat(any())).thenReturn(Map.of("stage", "collect"));

        mockMvc.perform(post("/api/agent/entry/chat")
                        .with(authentication(auth()))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"action\":\"start\",\"fileName\":\"d.txt\","
                                + "\"contentType\":\"text/plain\",\"contentBase64\":\"b64\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.stage").value("collect"));

        ArgumentCaptor<Map<String, Object>> payload = ArgumentCaptor.forClass(Map.class);
        verify(entryExtractClient).chat(payload.capture());
        assertThat(payload.getValue().get("action")).isEqualTo("start");
        assertThat(payload.getValue().get("user_id")).isEqualTo(7L);
        assertThat(payload.getValue().get("dept_ids")).isEqualTo(List.of(1L, 2L));
        assertThat(payload.getValue().get("data_scope")).isEqualTo("dept");
        assertThat(payload.getValue().get("file_name")).isEqualTo("d.txt");
    }

    @Test
    void shouldRejectStartWithoutFile() throws Exception {
        mockMvc.perform(post("/api/agent/entry/chat")
                        .with(authentication(auth()))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"action\":\"start\",\"fileName\":\"d.txt\"}"))
                .andExpect(status().isBadRequest());

        verify(entryExtractClient, never()).chat(any());
    }

    @Test
    void shouldRejectAnswerWithoutSession() throws Exception {
        mockMvc.perform(post("/api/agent/entry/chat")
                        .with(authentication(auth()))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"action\":\"answer\",\"answers\":{}}"))
                .andExpect(status().isBadRequest());

        verify(entryExtractClient, never()).chat(any());
    }

    @Test
    void shouldForwardAnswerSessionAndAnswers() throws Exception {
        stubUser();
        when(entryExtractClient.chat(any())).thenReturn(Map.of("stage", "created"));

        mockMvc.perform(post("/api/agent/entry/chat")
                        .with(authentication(auth()))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"action\":\"answer\","
                                + "\"session\":{\"sessionId\":\"s1\"},"
                                + "\"answers\":{\"header.po_no\":\"PO-1\"}}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.stage").value("created"));

        ArgumentCaptor<Map<String, Object>> payload = ArgumentCaptor.forClass(Map.class);
        verify(entryExtractClient).chat(payload.capture());
        assertThat(payload.getValue().get("session")).isNotNull();
        assertThat(payload.getValue().get("answers")).isNotNull();
    }

    @Test
    void shouldMapDownstreamFailureTo422() throws Exception {
        stubUser();
        when(entryExtractClient.chat(any())).thenThrow(new IllegalStateException("boom"));

        mockMvc.perform(post("/api/agent/entry/chat")
                        .with(authentication(auth()))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"action\":\"start\",\"fileName\":\"d.txt\","
                                + "\"contentBase64\":\"b64\"}"))
                .andExpect(status().isUnprocessableEntity());
    }
}
