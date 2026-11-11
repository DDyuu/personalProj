package com.erp.agent.entry;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

@Service
public class DocEntryService {

    private static final ObjectMapper MAPPER = new ObjectMapper();

    public record LineInput(Long poLineId, Long materialId, String materialCode,
                            BigDecimal qty, BigDecimal unitPrice, String batchNo) {
    }

    public record ApproveRequest(String receiptDate, Long warehouseId, List<LineInput> lines) {
    }

    private final DocEntryRepository repo;

    public DocEntryService(DocEntryRepository repo) {
        this.repo = repo;
    }

    public List<Map<String, Object>> list(String status, int limit) {
        return repo.listActions(status, limit);
    }

    public Map<String, Object> get(long actionId) {
        return repo.findAction(actionId)
                .orElseThrow(() -> new IllegalArgumentException("待确认动作不存在: " + actionId));
    }

    @Transactional
    public Map<String, Object> approve(long actionId, ApproveRequest req,
                                       long userId, List<Long> deptIds, boolean allScope) {
        DocEntryRepository.ActionRow action = repo.lockAction(actionId)
                .orElseThrow(() -> new IllegalArgumentException("待确认动作不存在: " + actionId));
        if (!"pending".equals(action.status())) {
            throw new IllegalStateException("动作已处理: " + action.status());
        }
        if (!"create_receipt_draft".equals(action.actionType())) {
            throw new IllegalStateException("不支持的动作类型: " + action.actionType());
        }

        Map<String, Object> payload = readMap(action.payload());
        // M2 工具落库的是扁平 payload（poNo/lines 直接在根上），M4 是 {"draft": {...}}，两者都要兼容。
        Map<String, Object> draft = payload.get("draft") instanceof Map<?, ?>
                ? asMap(payload.get("draft"))
                : new LinkedHashMap<>(payload);
        String poNo = str(draft.get("poNo"));
        if (poNo == null || poNo.isBlank()) {
            throw new IllegalArgumentException("草稿缺少采购订单号");
        }

        DocEntryRepository.PoHead po = repo.findApprovedPo(poNo, allScope ? null : deptIds)
                .orElseThrow(() -> new IllegalArgumentException(
                        "采购订单不存在、未审批或不在数据权限内: " + poNo));

        long warehouseId = resolveWarehouseId(req, draft);
        repo.findWarehouse(warehouseId)
                .orElseThrow(() -> new IllegalArgumentException("仓库不存在: " + warehouseId));

        LocalDate receiptDate = resolveReceiptDate(req, draft);
        List<Map<String, Object>> lines = req.lines() != null
                ? req.lines().stream().map(this::lineToMap).toList()
                : asList(draft.get("lines"));
        if (lines.isEmpty()) {
            throw new IllegalArgumentException("草稿没有行项目");
        }

        String grnNo = "GRN-" + receiptDate.format(DateTimeFormatter.BASIC_ISO_DATE) + "-" + actionId;
        if (repo.existsGrn(grnNo)) {
            throw new IllegalStateException("收货单已生成: " + grnNo);
        }

        long grnId = repo.insertGrn(grnNo, po.id(), receiptDate, warehouseId, userId);
        int lineNo = 0;
        for (Map<String, Object> line : lines) {
            lineNo++;
            DocEntryRepository.PoLineRow pl = resolvePoLine(po.id(), line, lineNo);
            BigDecimal qty = dec(line.get("qty"));
            if (qty == null || qty.signum() <= 0) {
                throw new IllegalArgumentException("第 " + lineNo + " 行数量必须大于 0");
            }
            BigDecimal remaining = nvl(pl.qty()).subtract(nvl(pl.receivedQty()));
            if (qty.compareTo(remaining) > 0) {
                throw new IllegalArgumentException("第 " + lineNo + " 行数量 " + qty
                        + " 超过 PO 剩余量 " + remaining);
            }
            String batchNo = str(line.get("batchNo"));
            if (batchNo == null || batchNo.isBlank()) {
                batchNo = "AUTO-" + receiptDate.format(DateTimeFormatter.BASIC_ISO_DATE)
                        + "-" + actionId + "-" + lineNo;
            }
            BigDecimal price = decOr(line.get("unitPrice"), pl.unitPrice());
            repo.insertGrnLine(grnId, pl.id(), pl.materialId(), qty, batchNo, price);
        }

        Map<String, Object> result = new LinkedHashMap<>();
        result.put("grnId", grnId);
        result.put("grnNo", grnNo);
        result.put("status", "DRAFT");
        Map<String, Object> stored = new LinkedHashMap<>(payload);
        stored.put("draft", draft);
        stored.put("result", result);
        repo.markApproved(actionId, userId, writeJson(stored));
        return result;
    }

    @Transactional
    public Map<String, Object> reject(long actionId, String reason, long userId) {
        DocEntryRepository.ActionRow action = repo.lockAction(actionId)
                .orElseThrow(() -> new IllegalArgumentException("待确认动作不存在: " + actionId));
        if (!"pending".equals(action.status())) {
            throw new IllegalStateException("动作已处理: " + action.status());
        }
        Map<String, Object> payload = readMap(action.payload());
        payload.put("rejectReason", reason == null ? "" : reason);
        repo.markRejected(actionId, userId, writeJson(payload));
        return Map.of("id", actionId, "status", "rejected");
    }

    private DocEntryRepository.PoLineRow resolvePoLine(long poId, Map<String, Object> line, int lineNo) {
        Long poLineId = num(line.get("poLineId"));
        if (poLineId != null) {
            return repo.lockPoLine(poLineId, poId)
                    .orElseThrow(() -> new IllegalArgumentException(
                            "第 " + lineNo + " 行不属于该采购订单: " + poLineId));
        }
        Long materialId = num(line.get("materialId"));
        String materialCode = firstNonBlank(str(line.get("materialCode")), str(line.get("material_code")));
        return repo.findPoLineByMaterial(poId, materialId, materialCode)
                .orElseThrow(() -> new IllegalArgumentException(
                        "第 " + lineNo + " 行无法映射到采购订单行"));
    }

    private long resolveWarehouseId(ApproveRequest req, Map<String, Object> draft) {
        if (req.warehouseId() != null) {
            return req.warehouseId();
        }
        Long draftId = num(draft.get("warehouseId"));
        if (draftId != null) {
            return draftId;
        }
        return repo.defaultWarehouse()
                .orElseThrow(() -> new IllegalStateException("系统没有可用仓库"))
                .id();
    }

    private LocalDate resolveReceiptDate(ApproveRequest req, Map<String, Object> draft) {
        String value = req.receiptDate() != null ? req.receiptDate() : str(draft.get("receiptDate"));
        if (value == null || value.isBlank()) {
            return LocalDate.now();
        }
        try {
            return LocalDate.parse(value);
        } catch (Exception e) {
            throw new IllegalArgumentException("收货日期格式非法: " + value);
        }
    }

    private Map<String, Object> lineToMap(LineInput line) {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("poLineId", line.poLineId());
        m.put("materialId", line.materialId());
        m.put("materialCode", line.materialCode());
        m.put("qty", line.qty());
        m.put("unitPrice", line.unitPrice());
        m.put("batchNo", line.batchNo());
        return m;
    }

    @SuppressWarnings("unchecked")
    private static Map<String, Object> readMap(String raw) {
        try {
            return raw == null || raw.isBlank() ? new LinkedHashMap<>()
                    : new LinkedHashMap<>(MAPPER.readValue(raw, Map.class));
        } catch (Exception e) {
            throw new IllegalArgumentException("动作 payload 不是合法 JSON", e);
        }
    }

    @SuppressWarnings("unchecked")
    private static Map<String, Object> asMap(Object value) {
        return value instanceof Map<?, ?> ? new LinkedHashMap<>((Map<String, Object>) value)
                : new LinkedHashMap<>();
    }

    @SuppressWarnings("unchecked")
    private static List<Map<String, Object>> asList(Object value) {
        if (!(value instanceof List<?> list)) {
            return List.of();
        }
        List<Map<String, Object>> out = new ArrayList<>();
        for (Object item : list) {
            if (item instanceof Map<?, ?> map) {
                out.add(new LinkedHashMap<>((Map<String, Object>) map));
            }
        }
        return out;
    }

    private static String writeJson(Object value) {
        try {
            return MAPPER.writeValueAsString(value);
        } catch (Exception e) {
            throw new IllegalStateException("payload 序列化失败", e);
        }
    }

    private static String str(Object value) {
        return value == null ? null : String.valueOf(value);
    }

    private static String firstNonBlank(String a, String b) {
        return a != null && !a.isBlank() ? a : b;
    }

    private static Long num(Object value) {
        if (value instanceof Number n) {
            return n.longValue();
        }
        if (value instanceof String s && !s.isBlank()) {
            try {
                return Long.parseLong(s.trim());
            } catch (NumberFormatException ignored) {
                return null;
            }
        }
        return null;
    }

    private static BigDecimal dec(Object value) {
        if (value == null) {
            return null;
        }
        try {
            return new BigDecimal(String.valueOf(value).trim());
        } catch (NumberFormatException e) {
            throw new IllegalArgumentException("数量不是合法数字: " + value);
        }
    }

    private static BigDecimal decOr(Object value, BigDecimal fallback) {
        BigDecimal parsed = dec(value);
        return parsed != null ? parsed : fallback;
    }

    private static BigDecimal nvl(BigDecimal value) {
        return value == null ? BigDecimal.ZERO : value;
    }
}
