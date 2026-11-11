package com.erp.ap.accrual;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Optional;

public interface ApAccrualRepository {

    record ReceivedNotInvoicedRow(long poId, long poLineId, long materialId, long supplierId,
                                  long deptId, BigDecimal unitPrice, BigDecimal receivedQty,
                                  BigDecimal invoicedQty) {
    }

    record AccrualRow(long id, String period, long poId, long poLineId, long materialId,
                      long supplierId, BigDecimal qty, BigDecimal unitPrice,
                      BigDecimal amount, String status, Long invoiceId) {
    }

    record AccrualView(long id, String period, String poNo, String supplierName,
                       String materialCode, String materialName, BigDecimal qty,
                       BigDecimal unitPrice, BigDecimal amount, String status,
                       String settledInvoiceNo, OffsetDateTime settledAt, long deptId) {
    }

    List<ReceivedNotInvoicedRow> receivedNotInvoiced(LocalDate cutoff);

    Optional<AccrualRow> find(String period, long poLineId);

    long insert(String period, ReceivedNotInvoicedRow row, BigDecimal qty, BigDecimal amount);

    void updateOpen(long accrualId, BigDecimal qty, BigDecimal amount);

    List<AccrualView> list(String period, String status, List<Long> deptIds);
}
