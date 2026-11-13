package com.erp.admin.biz;

import com.erp.admin.security.DataScopeResolver;
import com.erp.admin.security.JwtAuthFilter;
import com.erp.admin.security.JwtService;
import com.erp.admin.security.LoginUser;
import com.erp.admin.security.SecurityConfig;
import com.erp.admin.security.UserMapper;
import com.erp.trade.grn.GrnQueryService;
import com.erp.trade.po.PoQueryService;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.context.annotation.Import;
import org.springframework.test.context.TestPropertySource;
import org.springframework.test.web.servlet.MockMvc;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.List;
import java.util.Map;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.ArgumentMatchers.isNull;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.authentication;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@WebMvcTest(controllers = BizPurchaseController.class)
@Import({SecurityConfig.class, JwtAuthFilter.class, BizScopeSupport.class, BizExceptionHandler.class})
@TestPropertySource(properties = {
        "erp.internal-token=test-token",
        "erp.agent-svc.base-url=http://localhost:9999"
})
class BizPurchaseControllerTest {

    @Autowired
    private MockMvc mockMvc;

    @MockBean private JwtService jwtService;
    @MockBean private PoQueryService poQueryService;
    @MockBean private GrnQueryService grnQueryService;
    @MockBean private DataScopeResolver dataScopeResolver;
    @MockBean private UserMapper userMapper;

    private void loginAs(String scope, List<Long> deptIds) {
        when(userMapper.findById(7L)).thenReturn(Map.of(
                "user_id", 7L, "user_name", "buyer", "nick_name", "采购员", "dept_id", 2L));
        when(dataScopeResolver.resolve(eq(7L), eq("buyer"), eq("采购员"), eq(2L)))
                .thenReturn(new LoginUser(7L, "buyer", "采购员", 2L, deptIds, scope));
    }

    @Test
    void shouldRequireAuthentication() throws Exception {
        mockMvc.perform(get("/api/biz/purchase-orders"))
                .andExpect(status().isUnauthorized());
    }

    @Test
    void shouldPassDeptScopeToService() throws Exception {
        loginAs("dept", List.of(2L));
        when(poQueryService.list(isNull(), isNull(), isNull(), eq(50), eq(0), eq(List.of(2L))))
                .thenReturn(new PoQueryService.Page<>(List.of(
                        new PoQueryService.PoRow(9L, "PO-1", "S001", "供应商A",
                                LocalDate.of(2024, 1, 1), null, "APPROVED", 1,
                                BigDecimal.TEN, BigDecimal.ZERO, new BigDecimal("100"), false)), 1));

        mockMvc.perform(get("/api/biz/purchase-orders")
                        .with(authentication(
                                new org.springframework.security.authentication
                                        .UsernamePasswordAuthenticationToken(7L, null, List.of()))))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.total").value(1))
                .andExpect(jsonPath("$.items[0].poNo").value("PO-1"));

        verify(poQueryService).list(null, null, null, 50, 0, List.of(2L));
    }

    @Test
    void shouldCreateDraftWithCurrentUserDept() throws Exception {
        loginAs("dept", List.of(2L));
        when(poQueryService.create(any(PoQueryService.CreatePoRequest.class), eq(7L), eq(2L)))
                .thenReturn(new PoQueryService.PoDetail(
                        new PoQueryService.PoRow(42L, "PO-20240101-42", "S001", "供应商A",
                                java.time.LocalDate.of(2024, 1, 1), null, "DRAFT", 1,
                                BigDecimal.TEN, BigDecimal.ZERO, new BigDecimal("1500"), false),
                        List.of(), List.of()));

        mockMvc.perform(post("/api/biz/purchase-orders")
                        .contentType(org.springframework.http.MediaType.APPLICATION_JSON)
                        .content("""
                                {"supplierId":1,"orderDate":"2024-01-01",
                                 "lines":[{"materialId":10,"qty":10,"unitPrice":150}]}
                                """)
                        .with(authentication(new org.springframework.security.authentication
                                .UsernamePasswordAuthenticationToken(7L, null, List.of()))))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.head.poNo").value("PO-20240101-42"));
    }

    @Test
    void shouldMapValidationErrorTo422() throws Exception {
        loginAs("dept", List.of(2L));
        when(poQueryService.create(any(PoQueryService.CreatePoRequest.class), eq(7L), eq(2L)))
                .thenThrow(new IllegalArgumentException("至少需要一行采购明细"));

        mockMvc.perform(post("/api/biz/purchase-orders")
                        .contentType(org.springframework.http.MediaType.APPLICATION_JSON)
                        .content("{\"supplierId\":1,\"orderDate\":\"2024-01-01\",\"lines\":[]}")
                        .with(authentication(new org.springframework.security.authentication
                                .UsernamePasswordAuthenticationToken(7L, null, List.of()))))
                .andExpect(status().isUnprocessableEntity())
                .andExpect(jsonPath("$.message").value("至少需要一行采购明细"));
    }

    @Test
    void shouldCreateReceiptDraftFromPo() throws Exception {
        loginAs("dept", List.of(2L));
        when(grnQueryService.createFromPo(eq(9L), any(GrnQueryService.CreateGrnRequest.class),
                eq(7L), eq(List.of(2L))))
                .thenReturn(new GrnQueryService.GrnDetail(
                        new GrnQueryService.GrnRow(42L, "GRN-20240105-42", "PO-1", "供应商A",
                                LocalDate.of(2024, 1, 5), "主仓", "DRAFT",
                                java.math.BigDecimal.ZERO, java.math.BigDecimal.ZERO, false),
                        List.of()));

        mockMvc.perform(post("/api/biz/purchase-orders/9/receipts")
                        .contentType(org.springframework.http.MediaType.APPLICATION_JSON)
                        .content("""
                                {"receiptDate":"2024-01-05","warehouseId":1,
                                 "lines":[{"poLineId":10,"qty":40,"batchNo":""}]}
                                """)
                        .with(authentication(new org.springframework.security.authentication
                                .UsernamePasswordAuthenticationToken(7L, null, List.of()))))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.head.grnNo").value("GRN-20240105-42"));
    }
}
