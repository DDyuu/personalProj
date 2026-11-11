package com.erp.ap.accrual;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.LocalDate;
import java.time.YearMonth;
import java.util.List;
import java.util.Optional;

@Service
public class ApAccrualService {

    private static final BigDecimal ZERO = BigDecimal.ZERO;

    public record GenerateResult(String period, int created, int updated,
                                 int skippedSettled, BigDecimal totalAmount) {
    }

    private final ApAccrualRepository repo;

    public ApAccrualService(ApAccrualRepository repo) {
        this.repo = repo;
    }

    @Transactional
    public GenerateResult generate(String period, List<Long> deptIds) {
        YearMonth month = parsePeriod(period);
        LocalDate cutoff = month.atEndOfMonth();

        int created = 0;
        int updated = 0;
        int skipped = 0;
        BigDecimal total = ZERO;

        for (ApAccrualRepository.ReceivedNotInvoicedRow row : repo.receivedNotInvoiced(cutoff)) {
            if (deptIds != null && !deptIds.contains(row.deptId())) {
                continue;
            }
            BigDecimal qty = row.receivedQty().subtract(row.invoicedQty());
            if (qty.signum() <= 0) {
                continue;
            }
            BigDecimal amount = qty.multiply(row.unitPrice()).setScale(2, RoundingMode.HALF_UP);
            Optional<ApAccrualRepository.AccrualRow> existing = repo.find(period, row.poLineId());
            if (existing.isPresent()) {
                if ("OPEN".equals(existing.get().status())) {
                    repo.updateOpen(existing.get().id(), qty, amount);
                    updated++;
                    total = total.add(amount);
                } else {
                    skipped++;
                }
            } else {
                repo.insert(period, row, qty, amount);
                created++;
                total = total.add(amount);
            }
        }
        return new GenerateResult(period, created, updated, skipped,
                total.setScale(2, RoundingMode.HALF_UP));
    }

    public List<ApAccrualRepository.AccrualView> list(String period, String status,
                                                      List<Long> deptIds) {
        return repo.list(period, status, deptIds);
    }

    private static YearMonth parsePeriod(String period) {
        if (period == null || !period.matches("\\d{4}-\\d{2}")) {
            throw new IllegalArgumentException("期间格式必须为 YYYY-MM: " + period);
        }
        try {
            return YearMonth.parse(period);
        } catch (Exception e) {
            throw new IllegalArgumentException("期间格式必须为 YYYY-MM: " + period);
        }
    }
}
