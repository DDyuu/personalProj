package com.erp.ap.invoice;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.Collection;

/**
 * 三单匹配的确定性口径。阈值写死在代码里，不交给模型判断。
 *
 * <p>数量口径：本次开票数量不得超过「已过账收货数量 - 累计已开票数量」。
 * 价格口径：与 PO 单价偏差 > 5% 记为价格差异；> 10% 在原因中标记 HIGH。</p>
 */
public final class ApMatchPolicy {

    public static final BigDecimal PRICE_WARN_PCT = new BigDecimal("5");
    public static final BigDecimal PRICE_HIGH_PCT = new BigDecimal("10");

    private static final BigDecimal HUNDRED = new BigDecimal("100");
    private static final BigDecimal EPSILON = new BigDecimal("0.0001");

    private ApMatchPolicy() {
    }

    public record Input(
            Long poLineId,
            boolean poLineFound,
            BigDecimal poQty,
            BigDecimal receivedQty,
            BigDecimal invoicedQtyPrev,
            BigDecimal invoiceQty,
            BigDecimal poPrice,
            BigDecimal invoicePrice) {
    }

    public record Result(
            String status,
            BigDecimal qtyDiff,
            BigDecimal priceDiffPct,
            BigDecimal amountDiff,
            String reason) {
    }

    public static Result evaluate(Input in) {
        BigDecimal invoiceQty = nvl(in.invoiceQty());
        BigDecimal poPrice = nvl(in.poPrice());
        BigDecimal invoicePrice = nvl(in.invoicePrice());
        BigDecimal amountDiff = invoiceQty.multiply(invoicePrice.subtract(poPrice))
                .setScale(2, RoundingMode.HALF_UP);
        BigDecimal priceDiffPct = poPrice.signum() == 0
                ? null
                : invoicePrice.subtract(poPrice).multiply(HUNDRED)
                        .divide(poPrice, 4, RoundingMode.HALF_UP);

        if (!in.poLineFound() || in.poLineId() == null) {
            return new Result("NO_PO_LINE", null, priceDiffPct, amountDiff,
                    "物料未映射到采购订单行");
        }

        BigDecimal received = nvl(in.receivedQty());
        BigDecimal remaining = received.subtract(nvl(in.invoicedQtyPrev()));
        BigDecimal qtyDiff = remaining.subtract(invoiceQty);

        if (received.signum() <= 0) {
            return new Result("NO_RECEIPT", qtyDiff, priceDiffPct, amountDiff,
                    "该采购行尚未过账收货");
        }
        if (invoiceQty.compareTo(remaining.add(EPSILON)) > 0) {
            return new Result("QTY_OVER", qtyDiff, priceDiffPct, amountDiff,
                    "开票数量 " + plain(invoiceQty) + " 超过剩余可开票数量 " + plain(remaining));
        }
        if (priceDiffPct != null && priceDiffPct.abs().compareTo(PRICE_WARN_PCT) > 0) {
            String level = priceDiffPct.abs().compareTo(PRICE_HIGH_PCT) > 0 ? "HIGH" : "WARN";
            return new Result("PRICE_VARIANCE", qtyDiff, priceDiffPct, amountDiff,
                    "单价偏差 " + plain(priceDiffPct) + "%（" + level + "）");
        }
        return new Result("MATCHED", qtyDiff, priceDiffPct, amountDiff, null);
    }

    /** 阻断类差异优先于价格差异：只要有一行不可开票，整张发票就是 EXCEPTION。 */
    public static String invoiceStatus(Collection<Result> results) {
        boolean variance = false;
        for (Result result : results) {
            switch (result.status()) {
                case "NO_PO_LINE", "NO_RECEIPT", "QTY_OVER" -> {
                    return "EXCEPTION";
                }
                case "PRICE_VARIANCE" -> variance = true;
                default -> {
                }
            }
        }
        return variance ? "VARIANCE" : "MATCHED";
    }

    private static BigDecimal nvl(BigDecimal value) {
        return value == null ? BigDecimal.ZERO : value;
    }

    private static String plain(BigDecimal value) {
        return value.stripTrailingZeros().toPlainString();
    }
}
