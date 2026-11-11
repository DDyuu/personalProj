package com.erp.ap.invoice;

import com.erp.common.event.DomainEvent;
import com.erp.common.event.EventPublisher;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.LocalDate;
import java.time.YearMonth;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

@Service
public class ApInvoiceService {

    private static final ObjectMapper MAPPER = new ObjectMapper();
    private static final BigDecimal ZERO = BigDecimal.ZERO;

    public record RegisterLine(Long poLineId, Long materialId,
                               BigDecimal qty, BigDecimal unitPrice) {
    }

    public record RegisterRequest(String invoiceNo, Long supplierId, Long poId,
                                  String invoiceDate, BigDecimal amountExclTax,
                                  BigDecimal taxAmount, List<RegisterLine> lines) {
    }

    public record InvoiceView(ApInvoiceRepository.InvoiceHead head,
                              List<ApInvoiceRepository.InvoiceLineView> lines) {
    }

    private final ApInvoiceRepository repo;
    private final EventPublisher eventPublisher;

    public ApInvoiceService(ApInvoiceRepository repo, EventPublisher eventPublisher) {
        this.repo = repo;
        this.eventPublisher = eventPublisher;
    }

    public List<ApInvoiceRepository.InvoiceHead> list(String status, int limit, List<Long> deptIds) {
        return repo.listHeads(status, limit, deptIds);
    }

    public InvoiceView get(long invoiceId, List<Long> deptIds) {
        ApInvoiceRepository.InvoiceHead head = repo.findHead(invoiceId)
                .orElseThrow(() -> new ApNotFoundException("发票不存在: " + invoiceId));
        assertVisible(head, deptIds);
        return new InvoiceView(head, repo.findLineViews(invoiceId));
    }

    @Transactional
    public InvoiceView register(RegisterRequest req, long userId, List<Long> deptIds) {
        validate(req);

        ApInvoiceRepository.PoSnapshot po = repo.lockPo(req.poId())
                .orElseThrow(() -> new ApNotFoundException("采购订单不存在: " + req.poId()));
        if (!"APPROVED".equals(po.status()) && !"CLOSED".equals(po.status())) {
            throw new IllegalArgumentException("采购订单未审批，不能登记发票: " + po.poNo());
        }
        if (po.supplierId() != req.supplierId()) {
            throw new IllegalArgumentException("发票供应商与采购订单供应商不一致");
        }
        if (deptIds != null && !deptIds.contains(po.deptId())) {
            throw new ApNotFoundException("采购订单不存在: " + req.poId());
        }
        if (repo.existsInvoice(req.supplierId(), req.invoiceNo().trim())) {
            throw new ApConflictException("发票已登记: " + req.invoiceNo().trim());
        }

        LocalDate invoiceDate = parseDate(req.invoiceDate());
        BigDecimal linesAmount = req.lines().stream()
                .map(line -> line.qty().multiply(line.unitPrice()).setScale(2, RoundingMode.HALF_UP))
                .reduce(ZERO, BigDecimal::add);
        BigDecimal amountExclTax = req.amountExclTax() == null
                ? linesAmount : req.amountExclTax().setScale(2, RoundingMode.HALF_UP);
        BigDecimal taxAmount = req.taxAmount() == null
                ? ZERO.setScale(2, RoundingMode.HALF_UP)
                : req.taxAmount().setScale(2, RoundingMode.HALF_UP);
        if (amountExclTax.signum() < 0 || taxAmount.signum() < 0) {
            throw new IllegalArgumentException("发票金额不能为负数");
        }
        BigDecimal amountTotal = amountExclTax.add(taxAmount).setScale(2, RoundingMode.HALF_UP);

        long invoiceId = repo.insertInvoice(new ApInvoiceRepository.InvoiceDraft(
                req.invoiceNo().trim(), req.supplierId(), po.id(), invoiceDate,
                amountExclTax, taxAmount, amountTotal, userId));

        String period = YearMonth.from(invoiceDate).toString();
        List<ApMatchPolicy.Result> results = new ArrayList<>();
        List<Map<String, Object>> eventLines = new ArrayList<>();
        Map<Long, BigDecimal> addedInThisInvoice = new HashMap<>();

        int lineNo = 0;
        for (RegisterLine line : req.lines()) {
            lineNo++;
            ApInvoiceRepository.PoLineSnapshot poLine = resolvePoLine(po.id(), line);
            BigDecimal invoicedPrev = poLine == null
                    ? ZERO
                    : repo.sumInvoicedQty(poLine.id(), invoiceId)
                            .add(addedInThisInvoice.getOrDefault(poLine.id(), ZERO));

            ApMatchPolicy.Result result = ApMatchPolicy.evaluate(new ApMatchPolicy.Input(
                    poLine == null ? null : poLine.id(),
                    poLine != null,
                    poLine == null ? null : poLine.qty(),
                    poLine == null ? null : poLine.receivedQty(),
                    invoicedPrev,
                    line.qty(),
                    poLine == null ? null : poLine.unitPrice(),
                    line.unitPrice()));
            results.add(result);

            BigDecimal amount = line.qty().multiply(line.unitPrice()).setScale(2, RoundingMode.HALF_UP);
            long invoiceLineId = repo.insertInvoiceLine(invoiceId,
                    new ApInvoiceRepository.LineDraft(lineNo, line.materialId(),
                            poLine == null ? null : poLine.id(),
                            line.qty(), line.unitPrice(), amount));
            repo.insertMatch(new ApInvoiceRepository.MatchDraft(
                    invoiceId,
                    invoiceLineId,
                    poLine == null ? null : poLine.id(),
                    poLine == null ? null : poLine.qty(),
                    poLine == null ? null : poLine.receivedQty(),
                    poLine == null ? null : invoicedPrev,
                    line.qty(),
                    poLine == null ? null : poLine.unitPrice(),
                    line.unitPrice(),
                    result.qtyDiff(),
                    result.priceDiffPct(),
                    result.amountDiff(),
                    result.status(),
                    reasonsJson(result)));

            if (poLine != null) {
                addedInThisInvoice.merge(poLine.id(), line.qty(), BigDecimal::add);
                if ("MATCHED".equals(result.status()) || "PRICE_VARIANCE".equals(result.status())) {
                    settleAccruals(poLine.id(), period, invoiceId);
                }
            }

            Map<String, Object> eventLine = new LinkedHashMap<>();
            eventLine.put("poLineId", poLine == null ? null : poLine.id());
            eventLine.put("materialId", line.materialId());
            eventLine.put("invoiceQty", line.qty());
            eventLine.put("poPrice", poLine == null ? null : poLine.unitPrice());
            eventLine.put("invoicePrice", line.unitPrice());
            eventLine.put("amountDiff", result.amountDiff());
            eventLine.put("matchStatus", result.status());
            eventLines.add(eventLine);
        }

        String invoiceStatus = ApMatchPolicy.invoiceStatus(results);
        repo.updateInvoiceStatus(invoiceId, invoiceStatus);

        String finalStatus = invoiceStatus;
        publishAfterCommit(DomainEvent.draft(
                "erp.invoice.received", "erp-ap", req.invoiceNo().trim(),
                eventPayload(invoiceId, req, po, finalStatus, amountTotal, eventLines)));

        return get(invoiceId, null);
    }

    @Transactional
    public ApInvoiceRepository.InvoiceHead approve(long invoiceId, String reason,
                                                   long userId, List<Long> deptIds) {
        ApInvoiceRepository.InvoiceHead head = repo.lockHead(invoiceId)
                .orElseThrow(() -> new ApNotFoundException("发票不存在: " + invoiceId));
        assertVisible(head, deptIds);
        if ("APPROVED".equals(head.status()) || "MATCHED".equals(head.status())) {
            throw new ApConflictException("发票无需放行: " + head.status());
        }
        if (!"VARIANCE".equals(head.status()) && !"EXCEPTION".equals(head.status())) {
            throw new ApConflictException("当前状态不允许放行: " + head.status());
        }
        String note = reason == null ? "" : reason.trim();
        if ("EXCEPTION".equals(head.status()) && note.isBlank()) {
            throw new IllegalArgumentException("存在阻断差异，放行必须填写理由");
        }
        repo.approve(invoiceId, userId, note);
        return repo.findHead(invoiceId)
                .orElseThrow(() -> new ApNotFoundException("发票不存在: " + invoiceId));
    }

    private void settleAccruals(long poLineId, String period, long invoiceId) {
        List<ApInvoiceRepository.AccrualRow> accruals = repo.findOpenAccruals(poLineId, period);
        if (accruals.isEmpty()) {
            return;
        }
        repo.settleAccruals(accruals.stream().map(ApInvoiceRepository.AccrualRow::id).toList(), invoiceId);
    }

    private ApInvoiceRepository.PoLineSnapshot resolvePoLine(long poId, RegisterLine line) {
        if (line.poLineId() != null) {
            return repo.lockPoLine(line.poLineId(), poId).orElse(null);
        }
        List<ApInvoiceRepository.PoLineSnapshot> candidates =
                repo.lockPoLinesByMaterial(poId, line.materialId());
        return candidates.size() == 1 ? candidates.get(0) : null;
    }

    private static void validate(RegisterRequest req) {
        if (req == null) {
            throw new IllegalArgumentException("请求体不能为空");
        }
        if (req.invoiceNo() == null || req.invoiceNo().isBlank()) {
            throw new IllegalArgumentException("发票号不能为空");
        }
        if (req.supplierId() == null || req.supplierId() <= 0) {
            throw new IllegalArgumentException("供应商不能为空");
        }
        if (req.poId() == null || req.poId() <= 0) {
            throw new IllegalArgumentException("采购订单不能为空");
        }
        if (req.lines() == null || req.lines().isEmpty()) {
            throw new IllegalArgumentException("发票至少需要一行");
        }
        int lineNo = 0;
        for (RegisterLine line : req.lines()) {
            lineNo++;
            if (line.materialId() == null || line.materialId() <= 0) {
                throw new IllegalArgumentException("第 " + lineNo + " 行物料不能为空");
            }
            if (line.qty() == null || line.qty().signum() <= 0) {
                throw new IllegalArgumentException("第 " + lineNo + " 行数量必须大于 0");
            }
            if (line.unitPrice() == null || line.unitPrice().signum() < 0) {
                throw new IllegalArgumentException("第 " + lineNo + " 行单价不能为负");
            }
        }
    }

    private static LocalDate parseDate(String value) {
        if (value == null || value.isBlank()) {
            throw new IllegalArgumentException("发票日期不能为空");
        }
        try {
            return LocalDate.parse(value);
        } catch (Exception e) {
            throw new IllegalArgumentException("发票日期格式非法: " + value);
        }
    }

    private static String reasonsJson(ApMatchPolicy.Result result) {
        if (result.reason() == null || result.reason().isBlank()) {
            return "[]";
        }
        try {
            return MAPPER.writeValueAsString(List.of(Map.of(
                    "code", result.status(),
                    "message", result.reason())));
        } catch (Exception e) {
            throw new IllegalStateException("匹配原因序列化失败", e);
        }
    }

    private Map<String, Object> eventPayload(long invoiceId, RegisterRequest req,
                                             ApInvoiceRepository.PoSnapshot po,
                                             String status, BigDecimal amountTotal,
                                             List<Map<String, Object>> lines) {
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("invoiceId", invoiceId);
        payload.put("invoiceNo", req.invoiceNo().trim());
        payload.put("supplierId", req.supplierId());
        payload.put("poId", po.id());
        payload.put("poNo", po.poNo());
        payload.put("matchStatus", status);
        payload.put("amountTotal", amountTotal);
        payload.put("lines", lines);
        return payload;
    }

    private void publishAfterCommit(DomainEvent event) {
        if (TransactionSynchronizationManager.isSynchronizationActive()) {
            TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization() {
                @Override
                public void afterCommit() {
                    eventPublisher.publish(event);
                }
            });
        } else {
            eventPublisher.publish(event);
        }
    }

    private static void assertVisible(ApInvoiceRepository.InvoiceHead head, List<Long> deptIds) {
        if (deptIds != null && !deptIds.contains(head.deptId())) {
            throw new ApNotFoundException("发票不存在: " + head.id());
        }
    }
}
