package com.erp.admin.biz;

import com.erp.admin.security.DataScopeResolver;
import com.erp.admin.security.JwtAuthFilter;
import com.erp.admin.security.JwtService;
import com.erp.admin.security.LoginUser;
import com.erp.admin.security.SecurityConfig;
import com.erp.admin.security.UserMapper;
import com.erp.stock.query.StockQueryService;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.context.annotation.Import;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.test.context.TestPropertySource;
import org.springframework.test.web.servlet.MockMvc;

import java.math.BigDecimal;
import java.util.List;
import java.util.Map;

import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.ArgumentMatchers.isNull;
import static org.mockito.Mockito.when;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.authentication;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@WebMvcTest(controllers = BizStockController.class)
@Import({SecurityConfig.class, JwtAuthFilter.class, BizScopeSupport.class, BizExceptionHandler.class})
@TestPropertySource(properties = {
        "erp.internal-token=test-token",
        "erp.agent-svc.base-url=http://localhost:9999"
})
class BizStockControllerTest {

    @Autowired private MockMvc mockMvc;
    @MockBean private JwtService jwtService;
    @MockBean private StockQueryService stockQueryService;
    @MockBean private DataScopeResolver dataScopeResolver;
    @MockBean private UserMapper userMapper;

    @Test
    void shouldRequireAuthentication() throws Exception {
        mockMvc.perform(get("/api/biz/stock/summary"))
                .andExpect(status().isUnauthorized());
    }

    @Test
    void shouldReturnSummaryForAllScope() throws Exception {
        when(userMapper.findById(1L)).thenReturn(Map.of(
                "user_id", 1L, "user_name", "admin", "nick_name", "管理员", "dept_id", 1L));
        when(dataScopeResolver.resolve(eq(1L), eq("admin"), eq("管理员"), eq(1L)))
                .thenReturn(new LoginUser(1L, "admin", "管理员", 1L, null, "all"));
        when(stockQueryService.summary(isNull())).thenReturn(
                new StockQueryService.StockSummary(10, 4, BigDecimal.TEN,
                        new BigDecimal("1000"), 2, List.of()));

        mockMvc.perform(get("/api/biz/stock/summary")
                        .with(authentication(new UsernamePasswordAuthenticationToken(
                                1L, null, List.of()))))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.batchCount").value(10))
                .andExpect(jsonPath("$.slowMovingCount").value(2));
    }
}
