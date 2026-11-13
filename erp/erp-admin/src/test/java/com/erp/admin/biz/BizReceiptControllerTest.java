package com.erp.admin.biz;

import com.erp.admin.security.DataScopeResolver;
import com.erp.admin.security.JwtAuthFilter;
import com.erp.admin.security.JwtService;
import com.erp.admin.security.LoginUser;
import com.erp.admin.security.SecurityConfig;
import com.erp.admin.security.UserMapper;
import com.erp.trade.grn.GrnQueryService;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.context.annotation.Import;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.test.context.TestPropertySource;
import org.springframework.test.web.servlet.MockMvc;

import java.util.List;
import java.util.Map;

import static org.mockito.ArgumentMatchers.anyList;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.when;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.authentication;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@WebMvcTest(controllers = BizReceiptController.class)
@Import({SecurityConfig.class, JwtAuthFilter.class, BizScopeSupport.class, BizExceptionHandler.class})
@TestPropertySource(properties = {
        "erp.internal-token=test-token",
        "erp.agent-svc.base-url=http://localhost:9999"
})
class BizReceiptControllerTest {

    @Autowired private MockMvc mockMvc;
    @MockBean private JwtService jwtService;
    @MockBean private GrnQueryService grnQueryService;
    @MockBean private DataScopeResolver dataScopeResolver;
    @MockBean private UserMapper userMapper;

    @Test
    void shouldRequireAuthentication() throws Exception {
        mockMvc.perform(get("/api/biz/receipts"))
                .andExpect(status().isUnauthorized());
    }

    @Test
    void shouldReturnEmptyItemsForDeptUserWithNoDept() throws Exception {
        when(userMapper.findById(7L)).thenReturn(Map.of(
                "user_id", 7L, "user_name", "buyer", "nick_name", "采购员", "dept_id", 2L));
        when(dataScopeResolver.resolve(eq(7L), eq("buyer"), eq("采购员"), eq(2L)))
                .thenReturn(new LoginUser(7L, "buyer", "采购员", 2L, List.of(), "dept"));
        when(grnQueryService.list(eq(null), eq(null), eq(50), eq(0), anyList()))
                .thenReturn(new GrnQueryService.Page<>(List.of(), 0));

        mockMvc.perform(get("/api/biz/receipts")
                        .with(authentication(new UsernamePasswordAuthenticationToken(7L, null, List.of()))))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.total").value(0))
                .andExpect(jsonPath("$.items").isEmpty());
    }
}
