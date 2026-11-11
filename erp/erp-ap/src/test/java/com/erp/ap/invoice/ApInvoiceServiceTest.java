package com.erp.ap.invoice;

import com.erp.common.event.DomainEvent;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class ApInvoiceServiceTest {

    private FakeApInvoiceRepository repo;
    private List<DomainEvent> events;
    private ApInvoiceService service;

    @BeforeEach
    void setUp() {
        repo = new FakeApInvoiceRepository();
        repo.pos.put(1L, new ApInvoiceRepository.PoSnapshot(
                1L, "PO-0001", 10L, "APPROVED", 2L));
        repo.poLines.add(new ApInvoiceRepository.PoLineSnapshot(
                100L, 1L, 5L, new BigDecimal("1000"), new BigDecimal("100"), new BigDecimal("100")));
        events = new ArrayList<>();
        service = new ApInvoiceService(repo, events::add);
    }

    private static ApInvoiceService.RegisterRequest request(String invoiceNo,
                                                            BigDecimal qty, BigDecimal price) {
        return request(invoiceNo, 10L, qty, price);
    }

    private static ApInvoiceService.RegisterRequest request(String invoiceNo, long supplierId,
                                                            BigDecimal qty, BigDecimal price) {
        return new ApInvoiceService.RegisterRequest(invoiceNo, supplierId, 1L, "2026-10-15",
                null, null, List.of(new ApInvoiceService.RegisterLine(
                100L, 5L, qty, price)));
    }

    @Test
    void registersMatchedInvoiceAndPublishesEvent() {
        ApInvoiceService.InvoiceView view = service.register(
                request("INV-001", new BigDecimal("10"), new BigDecimal("100")), 7L, null);

        assertThat(view.head().status()).isEqualTo("MATCHED");
        assertThat(view.lines()).hasSize(1);
        assertThat(view.lines().get(0).matchStatus()).isEqualTo("MATCHED");

        assertThat(events).hasSize(1);
        DomainEvent event = events.get(0);
        assertThat(event.eventType()).isEqualTo("erp.invoice.received");
        assertThat(event.source()).isEqualTo("erp-ap");
        assertThat(event.aggregateId()).isEqualTo("INV-001");
        assertThat(event.payload()).containsEntry("invoiceNo", "INV-001")
                .containsEntry("poNo", "PO-0001")
                .containsEntry("matchStatus", "MATCHED");
        assertThat((BigDecimal) event.payload().get("amountTotal"))
                .isEqualByComparingTo("1000.00");
        assertThat((List<?>) event.payload().get("lines")).hasSize(1);
    }

    @Test
    void flagsPriceVarianceOverFivePercentAndKeepsInvoiceAsVariance() {
        ApInvoiceService.InvoiceView view = service.register(
                request("INV-002", new BigDecimal("10"), new BigDecimal("106")), 7L, null);

        assertThat(view.head().status()).isEqualTo("VARIANCE");
        assertThat(view.lines().get(0).matchStatus()).isEqualTo("PRICE_VARIANCE");
        assertThat(view.lines().get(0).priceDiffPct()).isEqualByComparingTo("6");
        assertThat(view.head().varianceCount()).isEqualTo(1);
        assertThat(events).hasSize(1);
        assertThat(events.get(0).payload()).containsEntry("matchStatus", "VARIANCE");
    }

    @Test
    void blocksInvoiceQuantityExceedingRemainingReceived() {
        // 上次已开票 60，本次 41 超过剩余可开票 40
        repo.seedInvoicedQty(900L, 100L, new BigDecimal("60"));

        ApInvoiceService.InvoiceView view = service.register(
                request("INV-003", new BigDecimal("41"), new BigDecimal("100")), 7L, null);

        assertThat(view.head().status()).isEqualTo("EXCEPTION");
        assertThat(view.lines().get(0).matchStatus()).isEqualTo("QTY_OVER");
        assertThat(view.head().exceptionCount()).isEqualTo(1);
    }

    @Test
    void blocksInvoiceWhenNoReceiptPosted() {
        repo.poLines.clear();
        repo.poLines.add(new ApInvoiceRepository.PoLineSnapshot(
                100L, 1L, 5L, new BigDecimal("1000"), BigDecimal.ZERO, new BigDecimal("100")));

        ApInvoiceService.InvoiceView view = service.register(
                request("INV-004", new BigDecimal("10"), new BigDecimal("100")), 7L, null);

        assertThat(view.head().status()).isEqualTo("EXCEPTION");
        assertThat(view.lines().get(0).matchStatus()).isEqualTo("NO_RECEIPT");
    }

    @Test
    void rejectsDuplicateSupplierInvoiceNoWithoutWritingOrPublishing() {
        service.register(request("INV-005", new BigDecimal("10"), new BigDecimal("100")), 7L, null);

        assertThatThrownBy(() -> service.register(
                request("INV-005", new BigDecimal("10"), new BigDecimal("100")), 7L, null))
                .isInstanceOf(ApConflictException.class)
                .hasMessageContaining("发票已登记");

        assertThat(repo.heads).hasSize(1);
        assertThat(repo.matches).hasSize(1);
        assertThat(repo.insertInvoiceCalls).isEqualTo(1);
        assertThat(events).hasSize(1);
    }

    @Test
    void rejectsSupplierThatDiffersFromPurchaseOrder() {
        assertThatThrownBy(() -> service.register(
                request("INV-006", 11L, new BigDecimal("10"), new BigDecimal("100")), 7L, null))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessageContaining("供应商不一致");
        assertThat(repo.heads).isEmpty();
        assertThat(events).isEmpty();
    }

    @Test
    void rejectsPurchaseOrderThatIsNotApproved() {
        repo.pos.put(1L, new ApInvoiceRepository.PoSnapshot(
                1L, "PO-0001", 10L, "DRAFT", 2L));

        assertThatThrownBy(() -> service.register(
                request("INV-007", new BigDecimal("10"), new BigDecimal("100")), 7L, null))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessageContaining("采购订单未审批");
        assertThat(repo.heads).isEmpty();
        assertThat(events).isEmpty();
    }

    @Test
    void hidesPurchaseOrderOutsideDataPermissionScope() {
        repo.pos.put(1L, new ApInvoiceRepository.PoSnapshot(
                1L, "PO-0001", 10L, "APPROVED", 3L));

        assertThatThrownBy(() -> service.register(
                request("INV-008", new BigDecimal("10"), new BigDecimal("100")),
                7L, List.of(2L)))
                .isInstanceOf(ApNotFoundException.class)
                .hasMessageContaining("采购订单不存在");
        assertThat(repo.heads).isEmpty();
    }

    @Test
    void requiresReasonWhenApprovingExceptionInvoiceAndRejectsDuplicateApproval() {
        service.register(request("INV-009", new BigDecimal("101"), new BigDecimal("100")), 7L, null);
        long invoiceId = repo.heads.get(0).id;
        assertThat(repo.heads.get(0).status).isEqualTo("EXCEPTION");

        assertThatThrownBy(() -> service.approve(invoiceId, "   ", 9L, null))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessageContaining("放行必须填写理由");
        assertThat(repo.heads.get(0).status).isEqualTo("EXCEPTION");
        assertThat(repo.approvedBy).isNull();

        ApInvoiceRepository.InvoiceHead approved = service.approve(
                invoiceId, "已与采购确认", 9L, null);
        assertThat(approved.status()).isEqualTo("APPROVED");
        assertThat(repo.approvedBy).isEqualTo(9L);
        assertThat(repo.approvedNote).isEqualTo("已与采购确认");
        assertThat(repo.heads.get(0).approvedAt).isNotNull();

        assertThatThrownBy(() -> service.approve(invoiceId, "再次放行", 9L, null))
                .isInstanceOf(ApConflictException.class);
    }

    @Test
    void approvesVarianceInvoiceWithoutReason() {
        service.register(request("INV-010", new BigDecimal("10"), new BigDecimal("106")), 7L, null);
        long invoiceId = repo.heads.get(0).id;

        ApInvoiceRepository.InvoiceHead approved = service.approve(invoiceId, null, 9L, null);

        assertThat(approved.status()).isEqualTo("APPROVED");
        assertThat(repo.approvedBy).isEqualTo(9L);
        assertThat(repo.approvedNote).isEmpty();
    }

    @Test
    void hidesInvoiceOutsideDataPermissionScope() {
        service.register(request("INV-011", new BigDecimal("10"), new BigDecimal("100")), 7L, null);
        long invoiceId = repo.heads.get(0).id;

        assertThatThrownBy(() -> service.get(invoiceId, List.of(3L)))
                .isInstanceOf(ApNotFoundException.class)
                .hasMessageContaining("发票不存在");
    }

    static final class FakeApInvoiceRepository implements ApInvoiceRepository {

        final Map<Long, PoSnapshot> pos = new HashMap<>();
        final List<PoLineSnapshot> poLines = new ArrayList<>();
        final List<HeadRow> heads = new ArrayList<>();
        final Map<Long, List<LineRow>> lines = new HashMap<>();
        final List<MatchDraft> matches = new ArrayList<>();
        final Map<Long, List<AccrualRow>> accruals = new HashMap<>();

        long seq = 1;
        int insertInvoiceCalls;
        Long approvedBy;
        String approvedNote;

        void seedInvoicedQty(long invoiceId, long poLineId, BigDecimal qty) {
            long id = seq++;
            lines.computeIfAbsent(invoiceId, k -> new ArrayList<>())
                    .add(new LineRow(id, new LineDraft(1, 5L, poLineId, qty,
                            new BigDecimal("100"),
                            qty.multiply(new BigDecimal("100")).setScale(2, RoundingMode.HALF_UP))));
        }

        @Override
        public Optional<PoSnapshot> findPo(long poId) {
            throw new UnsupportedOperationException();
        }

        @Override
        public Optional<PoSnapshot> lockPo(long poId) {
            return Optional.ofNullable(pos.get(poId));
        }

        @Override
        public Optional<PoLineSnapshot> lockPoLine(long poLineId, long poId) {
            return poLines.stream()
                    .filter(l -> l.id() == poLineId && l.poId() == poId)
                    .findFirst();
        }

        @Override
        public List<PoLineSnapshot> lockPoLinesByMaterial(long poId, long materialId) {
            return poLines.stream()
                    .filter(l -> l.poId() == poId && l.materialId() == materialId)
                    .toList();
        }

        @Override
        public BigDecimal sumInvoicedQty(long poLineId, long excludeInvoiceId) {
            BigDecimal sum = BigDecimal.ZERO;
            for (Map.Entry<Long, List<LineRow>> entry : lines.entrySet()) {
                if (entry.getKey() == excludeInvoiceId) {
                    continue;
                }
                for (LineRow row : entry.getValue()) {
                    if (row.draft.poLineId() != null && row.draft.poLineId() == poLineId) {
                        sum = sum.add(row.draft.qty());
                    }
                }
            }
            return sum;
        }

        @Override
        public boolean existsInvoice(long supplierId, String invoiceNo) {
            return heads.stream().anyMatch(h -> h.supplierId == supplierId
                    && h.invoiceNo.equals(invoiceNo));
        }

        @Override
        public long insertInvoice(InvoiceDraft draft) {
            insertInvoiceCalls++;
            PoSnapshot po = pos.get(draft.poId());
            HeadRow head = new HeadRow();
            head.id = seq++;
            head.invoiceNo = draft.invoiceNo();
            head.supplierId = draft.supplierId();
            head.poId = draft.poId();
            head.invoiceDate = draft.invoiceDate();
            head.amountExclTax = draft.amountExclTax();
            head.taxAmount = draft.taxAmount();
            head.amountTotal = draft.amountTotal();
            head.deptId = po == null ? 0L : po.deptId();
            heads.add(head);
            return head.id;
        }

        @Override
        public long insertInvoiceLine(long invoiceId, LineDraft line) {
            long id = seq++;
            lines.computeIfAbsent(invoiceId, k -> new ArrayList<>()).add(new LineRow(id, line));
            return id;
        }

        @Override
        public void insertMatch(MatchDraft draft) {
            matches.add(draft);
        }

        @Override
        public void updateInvoiceStatus(long invoiceId, String status) {
            heads.stream().filter(h -> h.id == invoiceId)
                    .findFirst().ifPresent(h -> h.status = status);
        }

        @Override
        public Optional<InvoiceHead> findHead(long invoiceId) {
            return heads.stream().filter(h -> h.id == invoiceId).findFirst().map(this::toHead);
        }

        @Override
        public Optional<InvoiceHead> lockHead(long invoiceId) {
            return findHead(invoiceId);
        }

        @Override
        public List<InvoiceHead> listHeads(String status, int limit, List<Long> deptIds) {
            throw new UnsupportedOperationException();
        }

        @Override
        public List<InvoiceLineView> findLineViews(long invoiceId) {
            List<InvoiceLineView> views = new ArrayList<>();
            for (LineRow row : lines.getOrDefault(invoiceId, List.of())) {
                MatchDraft match = matches.stream()
                        .filter(m -> m.invoiceLineId() == row.id)
                        .findFirst().orElse(null);
                BigDecimal received = match == null ? null : match.receivedQty();
                BigDecimal prev = match == null ? null : match.invoicedQtyPrev();
                BigDecimal openQty = received == null ? null
                        : received.subtract(prev == null ? BigDecimal.ZERO : prev);
                views.add(new InvoiceLineView(
                        row.id, row.draft.lineNo(), row.draft.materialId(),
                        "M" + row.draft.materialId(), "Material-" + row.draft.materialId(),
                        row.draft.poLineId(), row.draft.qty(), row.draft.unitPrice(),
                        row.draft.amount(),
                        match == null ? null : match.poQty(), received, prev, openQty,
                        match == null ? null : match.poPrice(),
                        match == null ? null : match.qtyDiff(),
                        match == null ? null : match.priceDiffPct(),
                        match == null ? null : match.amountDiff(),
                        match == null ? "NO_PO_LINE" : match.status(), ""));
            }
            return views;
        }

        @Override
        public void approve(long invoiceId, long userId, String note) {
            heads.stream().filter(h -> h.id == invoiceId).findFirst().ifPresent(h -> {
                h.status = "APPROVED";
                h.approvedBy = userId;
                h.approvedAt = OffsetDateTime.now();
                h.matchNote = note;
            });
            approvedBy = userId;
            approvedNote = note;
        }

        @Override
        public List<AccrualRow> findOpenAccruals(long poLineId, String period) {
            return accruals.getOrDefault(poLineId, List.of()).stream()
                    .filter(a -> "OPEN".equals(a.status()) && a.period().compareTo(period) <= 0)
                    .toList();
        }

        @Override
        public void settleAccruals(List<Long> accrualIds, long invoiceId) {
            for (Map.Entry<Long, List<AccrualRow>> entry : accruals.entrySet()) {
                for (int i = 0; i < entry.getValue().size(); i++) {
                    AccrualRow row = entry.getValue().get(i);
                    if (accrualIds.contains(row.id())) {
                        entry.getValue().set(i, new AccrualRow(row.id(), row.period(),
                                row.poLineId(), row.qty(), row.unitPrice(), row.amount(), "SETTLED"));
                    }
                }
            }
        }

        private InvoiceHead toHead(HeadRow h) {
            int matched = 0;
            int variance = 0;
            int exception = 0;
            for (MatchDraft m : matches) {
                if (m.invoiceId() != h.id) {
                    continue;
                }
                switch (m.status()) {
                    case "MATCHED" -> matched++;
                    case "PRICE_VARIANCE" -> variance++;
                    case "QTY_OVER", "NO_RECEIPT", "NO_PO_LINE" -> exception++;
                    default -> {
                    }
                }
            }
            PoSnapshot po = pos.get(h.poId);
            return new InvoiceHead(h.id, h.invoiceNo, h.supplierId, "SUP-" + h.supplierId,
                    h.poId, po == null ? null : po.poNo(), h.invoiceDate,
                    h.amountExclTax, h.taxAmount, h.amountTotal, h.status, h.matchNote,
                    h.approvedBy, h.approvedAt, h.deptId, h.createdAt,
                    matched, variance, exception);
        }
    }

    static final class HeadRow {
        long id;
        String invoiceNo;
        long supplierId;
        long poId;
        LocalDate invoiceDate;
        BigDecimal amountExclTax;
        BigDecimal taxAmount;
        BigDecimal amountTotal;
        String status = "REGISTERED";
        String matchNote;
        Long approvedBy;
        OffsetDateTime approvedAt;
        long deptId;
        OffsetDateTime createdAt = OffsetDateTime.now();
    }

    static final class LineRow {
        final long id;
        final ApInvoiceRepository.LineDraft draft;

        LineRow(long id, ApInvoiceRepository.LineDraft draft) {
            this.id = id;
            this.draft = draft;
        }
    }
}
