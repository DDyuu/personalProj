package com.erp.ap.invoice;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Optional;

/**
 * 应付发票的持久化边界。服务层只依赖本接口，测试用内存实现。
 */
public interface ApInvoiceRepository {

    record PoSnapshot(long id, String poNo, long supplierId, String status, long deptId) {
    }

    record PoLineSnapshot(long id, long poId, long materialId,
                          BigDecimal qty, BigDecimal receivedQty, BigDecimal unitPrice) {
    }

    record InvoiceDraft(String invoiceNo, long supplierId, long poId, LocalDate invoiceDate,
                        BigDecimal amountExclTax, BigDecimal taxAmount, BigDecimal amountTotal,
                        long createdBy) {
    }

    record LineDraft(int lineNo, long materialId, Long poLineId,
                     BigDecimal qty, BigDecimal unitPrice, BigDecimal amount) {
    }

    record MatchDraft(long invoiceId, long invoiceLineId, Long poLineId, BigDecimal poQty,
                      BigDecimal receivedQty, BigDecimal invoicedQtyPrev, BigDecimal invoiceQty,
                      BigDecimal poPrice, BigDecimal invoicePrice, BigDecimal qtyDiff,
                      BigDecimal priceDiffPct, BigDecimal amountDiff,
                      String status, String reasonsJson) {
    }

    record InvoiceHead(long id, String invoiceNo, long supplierId, String supplierName,
                       long poId, String poNo, LocalDate invoiceDate,
                       BigDecimal amountExclTax, BigDecimal taxAmount, BigDecimal amountTotal,
                       String status, String matchNote, Long approvedBy, OffsetDateTime approvedAt,
                       long deptId, OffsetDateTime createdAt,
                       int matchedCount, int varianceCount, int exceptionCount) {
    }

    record InvoiceLineView(long id, int lineNo, long materialId, String materialCode,
                           String materialName, Long poLineId, BigDecimal qty,
                           BigDecimal unitPrice, BigDecimal amount, BigDecimal poQty,
                           BigDecimal receivedQty, BigDecimal invoicedQtyPrev, BigDecimal openQty,
                           BigDecimal poPrice, BigDecimal qtyDiff, BigDecimal priceDiffPct,
                           BigDecimal amountDiff, String matchStatus, String matchReason) {
    }

    record AccrualRow(long id, String period, long poLineId, BigDecimal qty,
                      BigDecimal unitPrice, BigDecimal amount, String status) {
    }

    Optional<PoSnapshot> findPo(long poId);

    Optional<PoSnapshot> lockPo(long poId);

    Optional<PoLineSnapshot> lockPoLine(long poLineId, long poId);

    List<PoLineSnapshot> lockPoLinesByMaterial(long poId, long materialId);

    BigDecimal sumInvoicedQty(long poLineId, long excludeInvoiceId);

    boolean existsInvoice(long supplierId, String invoiceNo);

    long insertInvoice(InvoiceDraft draft);

    long insertInvoiceLine(long invoiceId, LineDraft line);

    void insertMatch(MatchDraft draft);

    void updateInvoiceStatus(long invoiceId, String status);

    Optional<InvoiceHead> findHead(long invoiceId);

    Optional<InvoiceHead> lockHead(long invoiceId);

    List<InvoiceHead> listHeads(String status, int limit, List<Long> deptIds);

    List<InvoiceLineView> findLineViews(long invoiceId);

    void approve(long invoiceId, long userId, String note);

    List<AccrualRow> findOpenAccruals(long poLineId, String period);

    void settleAccruals(List<Long> accrualIds, long invoiceId);
}
