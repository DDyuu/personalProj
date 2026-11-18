package com.erp.admin.approval;

import com.erp.admin.security.PermissionRepository;
import com.erp.common.security.Permissions;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;

import java.sql.Timestamp;
import java.time.Instant;
import java.util.HashMap;
import java.util.Map;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class ApprovalServiceTest {

    private ApprovalRepository approvalRepository;
    private PermissionRepository permissionRepository;
    private ApprovalService service;

    @BeforeEach
    void setUp() {
        approvalRepository = mock(ApprovalRepository.class);
        permissionRepository = mock(PermissionRepository.class);
        service = new ApprovalService(approvalRepository, permissionRepository,
                new ObjectMapper());
    }

    @Test
    void createRejectsActionNotMatchingPermission() {
        when(permissionRepository.findRule(Permissions.PO_APPROVE))
                .thenReturn(Optional.of(rule(Permissions.PO_APPROVE, true, false)));

        assertThatThrownBy(() -> service.create(Permissions.PO_APPROVE, "post_grn",
                "po", "1", Map.of(), null, 7L))
                .isInstanceOf(ResponseStatusException.class)
                .satisfies(e -> assertThat(((ResponseStatusException) e).getStatusCode())
                        .isEqualTo(HttpStatus.BAD_REQUEST));
        verify(approvalRepository, never()).insert(anyString(), anyString(), anyString(),
                anyString(), anyString(), anyString(), any(), any(), anyLong(), any());
    }

    @Test
    void createRejectsAdminOnlyPermission() {
        when(permissionRepository.findRule(Permissions.SUPPLIER_RISK_REVIEW))
                .thenReturn(Optional.of(rule(Permissions.SUPPLIER_RISK_REVIEW, false, true)));

        assertThatThrownBy(() -> service.create(Permissions.SUPPLIER_RISK_REVIEW,
                "review", "supplier", "S-001", Map.of(), null, 7L))
                .isInstanceOf(ResponseStatusException.class)
                .satisfies(e -> assertThat(((ResponseStatusException) e).getStatusCode())
                        .isEqualTo(HttpStatus.BAD_REQUEST));
    }

    @Test
    void createInsertsPendingRequest() {
        when(permissionRepository.findRule(Permissions.GRN_POST))
                .thenReturn(Optional.of(rule(Permissions.GRN_POST, true, false)));
        when(approvalRepository.insert(eq("ui"), eq(Permissions.GRN_POST), eq("post_grn"),
                eq("grn"), eq("12"), anyString(), anyString(), eq("到货完成"),
                eq(7L), any(Timestamp.class))).thenReturn(1L);
        Map<String, Object> stored = row("pending", 7L,
                Timestamp.from(Instant.now().plusSeconds(3600)));
        when(approvalRepository.find(1L)).thenReturn(Optional.of(stored));

        Map<String, Object> result = service.create(Permissions.GRN_POST, "post_grn",
                "grn", "12", Map.of("source", "manual"), "到货完成", 7L);

        assertThat(result.get("status")).isEqualTo("pending");
        verify(approvalRepository).insert(eq("ui"), eq(Permissions.GRN_POST),
                eq("post_grn"), eq("grn"), eq("12"), anyString(), anyString(),
                eq("到货完成"), eq(7L), any(Timestamp.class));
    }

    @Test
    void decideRejectsSelfApproval() {
        Map<String, Object> locked = row("pending", 7L,
                Timestamp.from(Instant.now().plusSeconds(3600)));
        when(approvalRepository.lock(1L)).thenReturn(Optional.of(locked));

        assertThatThrownBy(() -> service.decide(1L, 7L, true, null))
                .isInstanceOf(ResponseStatusException.class)
                .satisfies(e -> assertThat(((ResponseStatusException) e).getStatusCode())
                        .isEqualTo(HttpStatus.CONFLICT));
        verify(approvalRepository, never()).updateDecision(anyLong(), anyString(),
                anyLong(), any());
    }

    @Test
    void decideMarksExpiredRequest() {
        Map<String, Object> locked = row("pending", 8L,
                Timestamp.from(Instant.now().minusSeconds(60)));
        when(approvalRepository.lock(1L)).thenReturn(Optional.of(locked));

        assertThatThrownBy(() -> service.decide(1L, 7L, true, null))
                .isInstanceOf(ResponseStatusException.class)
                .satisfies(e -> assertThat(((ResponseStatusException) e).getStatusCode())
                        .isEqualTo(HttpStatus.CONFLICT));
        verify(approvalRepository).markExpired(1L);
        verify(approvalRepository, never()).updateDecision(anyLong(), anyString(),
                anyLong(), any());
    }

    @Test
    void decideRejectsAlreadyHandledRequest() {
        Map<String, Object> locked = row("rejected", 8L,
                Timestamp.from(Instant.now().plusSeconds(3600)));
        when(approvalRepository.lock(1L)).thenReturn(Optional.of(locked));

        assertThatThrownBy(() -> service.decide(1L, 7L, true, null))
                .isInstanceOf(ResponseStatusException.class)
                .satisfies(e -> assertThat(((ResponseStatusException) e).getStatusCode())
                        .isEqualTo(HttpStatus.CONFLICT));
    }

    private PermissionRepository.PermissionRule rule(String code,
                                                     boolean approvalRequired,
                                                     boolean adminOnly) {
        return new PermissionRepository.PermissionRule(code, "WRITE", approvalRequired, adminOnly);
    }

    private Map<String, Object> row(String status, long requestedBy, Timestamp expiresAt) {
        Map<String, Object> row = new HashMap<>();
        row.put("status", status);
        row.put("requested_by", requestedBy);
        row.put("expires_at", expiresAt);
        return row;
    }
}
