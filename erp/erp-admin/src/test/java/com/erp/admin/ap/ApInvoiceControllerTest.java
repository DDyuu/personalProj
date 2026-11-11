package com.erp.admin.ap;

import com.erp.admin.security.DataScopeResolver;
import com.erp.admin.security.JwtAuthFilter;
import com.erp.admin.security.JwtService;
import com.erp.admin.security.LoginUser;
import com.erp.admin.security.SecurityConfig;
import com.erp.admin.security.UserMapper;
import com.erp.ap.accrual.ApAccrualService;
import com.erp.ap.invoice.ApConflictException;
import com.erp.ap.invoice.ApInvoiceService;
import com.erp.ap.invoice.ApNotFoundException;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.context.annotation.Import;
import org.springframework.http.MediaType;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.test.context.TestPropertySource;
import org.springframework.test.web.servlet.MockMvc;

import java.math.BigDecimal;
import java.util.List;
import java.util.Map;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyList;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.ArgumentMatchers.isNull;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.authentication;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@WebMvcTest(controllers = {ApInvoiceController.class, ApAccrualController.class})
@Import({SecurityConfig.class, JwtAuthFilter.class})
@TestPropertySource(properties = {
        "erp.internal-token=test-token",
        "erp.agent-svc.base-url=http://localhost:9999"
})
class ApInvoiceControllerTest {

    @Autowired
    private MockMvc mockMvc;

    @MockBean
    private JwtService jwtService;

    @MockBean
    private ApInvoiceService apInvoiceService;

    @MockBean
    private ApAccrualService apAccrualService;

    @MockBean
    private DataScopeResolver dataScopeResolver;

    @MockBean
    private UserMapper userMapper;

    @Test
    void shouldRequireAuthenticationWhenNotLoggedIn() throws Exception {
        mockMvc.perform(get("/api/ap/invoices"))
                .andExpect(status().isUnauthorized());
    }

    @Test
    void shouldListInvoicesWithStatusAndLimit() throws Exception {
        givenCurrentUser("dept", List.of(2L));
        when(apInvoiceService.list(eq("VARIANCE"), eq(50), eq(List.of(2L))))
                .thenReturn(List.of());

        mockMvc.perform(get("/api/ap/invoices")
                        .param("status", "VARIANCE")
                        .with(authentication(principal(7L))))
                .andExpect(status().isOk());

        verify(apInvoiceService).list("VARIANCE", 50, List.of(2L));
    }

    @Test
    void shouldReturnNotFoundWhenInvoiceMissing() throws Exception {
        givenCurrentUser("dept", List.of(2L));
        when(apInvoiceService.get(eq(9L), eq(List.of(2L))))
                .thenThrow(new ApNotFoundException("发票不存在: 9"));

        mockMvc.perform(get("/api/ap/invoices/9")
                        .with(authentication(principal(7L))))
                .andExpect(status().isNotFound());
    }

    @Test
    void shouldReturnConflictWhenRegisterDuplicated() throws Exception {
        givenCurrentUser("dept", List.of(2L));
        when(apInvoiceService.register(any(), eq(7L), anyList()))
                .thenThrow(new ApConflictException("发票已登记: INV-1"));

        mockMvc.perform(post("/api/ap/invoices")
                        .with(authentication(principal(7L)))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(registerBody()))
                .andExpect(status().isConflict());
    }

    @Test
    void shouldReturnUnprocessableEntityWhenRegisterInvalid() throws Exception {
        givenCurrentUser("dept", List.of(2L));
        when(apInvoiceService.register(any(), eq(7L), anyList()))
                .thenThrow(new IllegalArgumentException("发票号不能为空"));

        mockMvc.perform(post("/api/ap/invoices")
                        .with(authentication(principal(7L)))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(registerBody()))
                .andExpect(status().isUnprocessableEntity());
    }

    @Test
    void shouldApproveInvoiceWithReason() throws Exception {
        givenCurrentUser("dept", List.of(2L));

        mockMvc.perform(post("/api/ap/invoices/9/approve")
                        .with(authentication(principal(7L)))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"reason\":\"variance confirmed\"}"))
                .andExpect(status().isOk());

        verify(apInvoiceService).approve(9L, "variance confirmed", 7L, List.of(2L));
    }

    @Test
    void shouldGenerateAccrualsWithPeriod() throws Exception {
        givenCurrentUser("dept", List.of(2L));
        when(apAccrualService.generate(eq("2026-11"), eq(List.of(2L))))
                .thenReturn(new ApAccrualService.GenerateResult(
                        "2026-11", 1, 0, 0, new BigDecimal("10.00")));

        mockMvc.perform(post("/api/ap/accruals/generate")
                        .with(authentication(principal(7L)))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"period\":\"2026-11\"}"))
                .andExpect(status().isOk());

        verify(apAccrualService).generate("2026-11", List.of(2L));
    }

    @Test
    void shouldPassNullDeptIdsWhenDataScopeIsAll() throws Exception {
        givenCurrentUser("all", null);
        when(apInvoiceService.list(isNull(), eq(50), isNull())).thenReturn(List.of());

        mockMvc.perform(get("/api/ap/invoices")
                        .with(authentication(principal(7L))))
                .andExpect(status().isOk());

        verify(apInvoiceService).list(isNull(), eq(50), isNull());
    }

    private void givenCurrentUser(String dataScope, List<Long> deptIds) {
        when(userMapper.findById(7L)).thenReturn(Map.of(
                "user_id", 7L, "user_name", "finance", "nick_name", "财务", "dept_id", 2L));
        when(dataScopeResolver.resolve(any(), anyString(), anyString(), any()))
                .thenReturn(new LoginUser(7L, "finance", "财务", 2L, deptIds, dataScope));
    }

    private UsernamePasswordAuthenticationToken principal(Long userId) {
        return new UsernamePasswordAuthenticationToken(userId, "finance", List.of());
    }

    private String registerBody() {
        return "{\"invoiceNo\":\"INV-1\",\"supplierId\":1,\"poId\":2,\"invoiceDate\":\"2026-11-01\","
                + "\"lines\":[{\"materialId\":3,\"qty\":1,\"unitPrice\":10}]}";
    }
}
