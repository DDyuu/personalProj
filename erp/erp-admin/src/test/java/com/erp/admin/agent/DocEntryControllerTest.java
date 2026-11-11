package com.erp.admin.agent;

import com.erp.admin.security.DataScopeResolver;
import com.erp.admin.security.JwtAuthFilter;
import com.erp.admin.security.JwtService;
import com.erp.admin.security.LoginUser;
import com.erp.admin.security.SecurityConfig;
import com.erp.admin.security.UserMapper;
import com.erp.agent.entry.DocEntryService;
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
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.authentication;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@WebMvcTest(controllers = {DocEntryController.class, EntryExtractController.class})
@Import({SecurityConfig.class, JwtAuthFilter.class})
@TestPropertySource(properties = {
        "erp.internal-token=test-token",
        "erp.agent-svc.base-url=http://localhost:9999"
})
class DocEntryControllerTest {

    @Autowired
    private MockMvc mockMvc;

    /**
     * JwtAuthFilter 必须用真实实现：@MockBean 掉它会让 doFilter 不往下传链，
     * 鉴权过滤器整个被跳过，未认证请求会得到 200 而不是 401。
     */
    @MockBean
    private JwtService jwtService;

    @MockBean
    private DocEntryService docEntryService;

    @MockBean
    private EntryExtractClient entryExtractClient;

    @MockBean
    private DataScopeResolver dataScopeResolver;

    @MockBean
    private UserMapper userMapper;

    @Test
    void shouldRequireAuthenticationForActions() throws Exception {
        mockMvc.perform(get("/api/agent/entry/actions"))
                .andExpect(status().isUnauthorized());
    }

    @Test
    void shouldReturnBadRequestWhenApproveArgumentInvalid() throws Exception {
        givenCurrentUser();
        when(docEntryService.approve(eq(5L), any(), eq(7L), any(), eq(false)))
                .thenThrow(new IllegalArgumentException("草稿缺少采购订单号"));

        mockMvc.perform(post("/api/agent/entry/actions/5/approve")
                        .with(authentication(principal(7L)))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{}"))
                .andExpect(status().isBadRequest());
    }

    @Test
    void shouldReturnConflictWhenApproveStateInvalid() throws Exception {
        givenCurrentUser();
        when(docEntryService.approve(eq(5L), any(), eq(7L), any(), eq(false)))
                .thenThrow(new IllegalStateException("动作已处理: approved"));

        mockMvc.perform(post("/api/agent/entry/actions/5/approve")
                        .with(authentication(principal(7L)))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{}"))
                .andExpect(status().isConflict());
    }

    @Test
    void shouldRejectExtractWithEmptyContent() throws Exception {
        givenCurrentUser();

        mockMvc.perform(post("/api/agent/entry/extract")
                        .with(authentication(principal(7L)))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"fileName\":\"po.pdf\",\"contentBase64\":\"  \"}"))
                .andExpect(status().isBadRequest());
    }

    @Test
    @SuppressWarnings("unchecked")
    void shouldForwardExtractWithPrincipalScope() throws Exception {
        givenCurrentUser();
        when(entryExtractClient.extract(any())).thenReturn(Map.of("ok", true));

        mockMvc.perform(post("/api/agent/entry/extract")
                        .with(authentication(principal(7L)))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"fileName\":\"po.pdf\",\"contentType\":\"application/pdf\","
                                + "\"contentBase64\":\"QUJD\"}"))
                .andExpect(status().isOk());

        ArgumentCaptor<Map<String, Object>> captor = ArgumentCaptor.forClass(Map.class);
        verify(entryExtractClient).extract(captor.capture());
        Map<String, Object> payload = captor.getValue();
        assertThat(payload.get("user_id")).isEqualTo(7L);
        assertThat(payload.get("data_scope")).isEqualTo("dept");
        assertThat(payload.get("dept_ids")).isEqualTo(List.of(2L));
        assertThat(payload.get("file_name")).isEqualTo("po.pdf");
        assertThat(payload.get("content_type")).isEqualTo("application/pdf");
        assertThat(payload.get("content_b64")).isEqualTo("QUJD");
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
