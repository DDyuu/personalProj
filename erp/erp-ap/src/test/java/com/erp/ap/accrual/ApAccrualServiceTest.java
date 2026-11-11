package com.erp.ap.accrual;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.List;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class ApAccrualServiceTest {

    private FakeApAccrualRepository repo;
    private ApAccrualService service;

    @BeforeEach
    void setUp() {
        repo = new FakeApAccrualRepository();
        service = new ApAccrualService(repo);
    }

    private static ApAccrualRepository.ReceivedNotInvoicedRow received(
            long poLineId, long materialId, long deptId,
            String unitPrice, String receivedQty, String invoicedQty) {
        return new ApAccrualRepository.ReceivedNotInvoicedRow(
                1L, poLineId, materialId, 10L, deptId,
                new BigDecimal(unitPrice), new BigDecimal(receivedQty),
                new BigDecimal(invoicedQty));
    }

    @Test
    void createsAccrualsForReceivedNotInvoicedLines() {
        repo.receivedRows.addAll(List.of(
                received(100L, 5L, 2L, "12.345", "10", "4"),
                received(101L, 6L, 2L, "2.5", "5", "0")));

        ApAccrualService.GenerateResult result = service.generate("2026-10", null);

        assertThat(result.period()).isEqualTo("2026-10");
        assertThat(result.created()).isEqualTo(2);
        assertThat(result.updated()).isZero();
        assertThat(result.skippedSettled()).isZero();
        assertThat(result.totalAmount()).isEqualByComparingTo("86.57");
        assertThat(repo.cutoff).isEqualTo(LocalDate.of(2026, 10, 31));

        assertThat(repo.accruals).hasSize(2);
        assertThat(repo.accruals.get(0).qty()).isEqualByComparingTo("6");
        assertThat(repo.accruals.get(0).amount()).isEqualByComparingTo("74.07");
        assertThat(repo.accruals.get(0).status()).isEqualTo("OPEN");
        assertThat(repo.accruals.get(1).amount()).isEqualByComparingTo("12.50");
    }

    @Test
    void updatesExistingOpenAccrualsInsteadOfInsertingDuplicates() {
        repo.receivedRows.addAll(List.of(
                received(100L, 5L, 2L, "12.345", "10", "4"),
                received(101L, 6L, 2L, "2.5", "5", "0")));
        repo.seedAccrual("2026-10", 100L, "1.00", "OPEN");
        repo.seedAccrual("2026-10", 101L, "1.00", "OPEN");

        ApAccrualService.GenerateResult result = service.generate("2026-10", null);

        assertThat(result.created()).isZero();
        assertThat(result.updated()).isEqualTo(2);
        assertThat(result.skippedSettled()).isZero();
        assertThat(result.totalAmount()).isEqualByComparingTo("86.57");
        assertThat(repo.insertCalls).isZero();
        assertThat(repo.updateCalls).isEqualTo(2);
        assertThat(repo.accruals).hasSize(2);
        assertThat(repo.accruals.get(0).amount()).isEqualByComparingTo("74.07");
        assertThat(repo.accruals.get(1).amount()).isEqualByComparingTo("12.50");
    }

    @Test
    void skipsSettledAccrualsWithoutUpdatingThem() {
        repo.receivedRows.addAll(List.of(
                received(100L, 5L, 2L, "12.345", "10", "4"),
                received(101L, 6L, 2L, "2.5", "5", "0")));
        repo.seedAccrual("2026-10", 101L, "9.99", "SETTLED");

        ApAccrualService.GenerateResult result = service.generate("2026-10", null);

        assertThat(result.created()).isEqualTo(1);
        assertThat(result.updated()).isZero();
        assertThat(result.skippedSettled()).isEqualTo(1);
        assertThat(result.totalAmount()).isEqualByComparingTo("74.07");
        assertThat(repo.updateCalls).isZero();
        assertThat(repo.accruals).hasSize(2);
        ApAccrualRepository.AccrualRow settled = repo.accruals.stream()
                .filter(a -> a.poLineId() == 101L).findFirst().orElseThrow();
        assertThat(settled.status()).isEqualTo("SETTLED");
        assertThat(settled.amount()).isEqualByComparingTo("9.99");
    }

    @Test
    void filtersOutLinesOutsideDataPermissionScope() {
        repo.receivedRows.addAll(List.of(
                received(100L, 5L, 2L, "12.345", "10", "4"),
                received(101L, 6L, 3L, "2.5", "5", "0")));

        ApAccrualService.GenerateResult result = service.generate("2026-10", List.of(2L));

        assertThat(result.created()).isEqualTo(1);
        assertThat(repo.accruals).hasSize(1);
        assertThat(repo.accruals.get(0).poLineId()).isEqualTo(100L);
    }

    @Test
    void rejectsMalformedPeriod() {
        assertThatThrownBy(() -> service.generate("2026-1", null))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessageContaining("期间格式必须为 YYYY-MM");
        assertThatThrownBy(() -> service.generate("2026-13", null))
                .isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> service.generate(null, null))
                .isInstanceOf(IllegalArgumentException.class);
        assertThat(repo.accruals).isEmpty();
    }

    @Test
    void passesFiltersThroughToList() {
        repo.views.add(new ApAccrualRepository.AccrualView(
                1L, "2026-10", "PO-0001", "供应商A", "M-01", "物料A",
                new BigDecimal("6"), new BigDecimal("12.345"), new BigDecimal("74.07"),
                "OPEN", null, null, 2L));
        repo.views.add(new ApAccrualRepository.AccrualView(
                2L, "2026-10", "PO-0002", "供应商B", "M-02", "物料B",
                new BigDecimal("5"), new BigDecimal("2.5"), new BigDecimal("12.50"),
                "OPEN", null, null, 3L));

        List<ApAccrualRepository.AccrualView> views =
                service.list("2026-10", "OPEN", List.of(2L));

        assertThat(repo.listedPeriod).isEqualTo("2026-10");
        assertThat(repo.listedStatus).isEqualTo("OPEN");
        assertThat(repo.listedDeptIds).containsExactly(2L);
        assertThat(views).hasSize(1);
        assertThat(views.get(0).id()).isEqualTo(1L);
    }

    static final class FakeApAccrualRepository implements ApAccrualRepository {

        final List<ReceivedNotInvoicedRow> receivedRows = new ArrayList<>();
        final List<AccrualRow> accruals = new ArrayList<>();
        final List<AccrualView> views = new ArrayList<>();

        LocalDate cutoff;
        int insertCalls;
        int updateCalls;
        String listedPeriod;
        String listedStatus;
        List<Long> listedDeptIds;
        long seq = 1;

        void seedAccrual(String period, long poLineId, String amount, String status) {
            long id = seq++;
            accruals.add(new AccrualRow(id, period, 1L, poLineId, 5L, 10L,
                    new BigDecimal("1"), new BigDecimal("10"), new BigDecimal(amount),
                    status, null));
        }

        @Override
        public List<ReceivedNotInvoicedRow> receivedNotInvoiced(LocalDate cutoff) {
            this.cutoff = cutoff;
            return receivedRows;
        }

        @Override
        public Optional<AccrualRow> find(String period, long poLineId) {
            return accruals.stream()
                    .filter(a -> a.period().equals(period) && a.poLineId() == poLineId)
                    .findFirst();
        }

        @Override
        public long insert(String period, ReceivedNotInvoicedRow row,
                           BigDecimal qty, BigDecimal amount) {
            insertCalls++;
            long id = seq++;
            accruals.add(new AccrualRow(id, period, row.poId(), row.poLineId(),
                    row.materialId(), row.supplierId(), qty, row.unitPrice(), amount,
                    "OPEN", null));
            return id;
        }

        @Override
        public void updateOpen(long accrualId, BigDecimal qty, BigDecimal amount) {
            updateCalls++;
            for (int i = 0; i < accruals.size(); i++) {
                AccrualRow a = accruals.get(i);
                if (a.id() == accrualId) {
                    accruals.set(i, new AccrualRow(a.id(), a.period(), a.poId(),
                            a.poLineId(), a.materialId(), a.supplierId(), qty,
                            a.unitPrice(), amount, a.status(), a.invoiceId()));
                }
            }
        }

        @Override
        public List<AccrualView> list(String period, String status, List<Long> deptIds) {
            listedPeriod = period;
            listedStatus = status;
            listedDeptIds = deptIds;
            return views.stream()
                    .filter(v -> deptIds == null || deptIds.contains(v.deptId()))
                    .toList();
        }
    }
}
