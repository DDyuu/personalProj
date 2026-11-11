package com.erp.ap.invoice;

import org.junit.jupiter.api.Test;

import java.math.BigDecimal;
import java.util.List;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;

class ApMatchPolicyTest {

    private static ApMatchPolicy.Input input(String invoiceQty, String invoicePrice,
                                             String receivedQty, String invoicedPrev) {
        return new ApMatchPolicy.Input(
                1L,
                true,
                new BigDecimal("100"),
                new BigDecimal(receivedQty),
                new BigDecimal(invoicedPrev),
                new BigDecimal(invoiceQty),
                new BigDecimal("100"),
                new BigDecimal(invoicePrice));
    }

    @Test
    void matchesWhenQuantityAndPriceWithinTolerance() {
        ApMatchPolicy.Result result = ApMatchPolicy.evaluate(input("40", "100", "50", "0"));

        assertEquals("MATCHED", result.status());
        assertEquals(0, new BigDecimal("10").compareTo(result.qtyDiff()));
        assertEquals(0, BigDecimal.ZERO.compareTo(result.amountDiff()));
        assertNull(result.reason());
    }

    @Test
    void flagsPriceVarianceOverFivePercent() {
        ApMatchPolicy.Result result = ApMatchPolicy.evaluate(input("10", "106", "50", "0"));

        assertEquals("PRICE_VARIANCE", result.status());
        assertEquals(0, new BigDecimal("6").compareTo(result.priceDiffPct()));
        assertEquals(0, new BigDecimal("60.00").compareTo(result.amountDiff()));
    }

    @Test
    void marksHighSeverityInReasonOverTenPercent() {
        ApMatchPolicy.Result result = ApMatchPolicy.evaluate(input("10", "111", "50", "0"));

        assertEquals("PRICE_VARIANCE", result.status());
        assertEquals(true, result.reason().contains("HIGH"));
    }

    @Test
    void exactlyFivePercentIsStillMatched() {
        ApMatchPolicy.Result result = ApMatchPolicy.evaluate(input("10", "105", "50", "0"));

        assertEquals("MATCHED", result.status());
    }

    @Test
    void blocksWhenInvoiceQuantityExceedsRemainingReceived() {
        ApMatchPolicy.Result result = ApMatchPolicy.evaluate(input("21", "100", "50", "30"));

        assertEquals("QTY_OVER", result.status());
        assertEquals(0, new BigDecimal("-1").compareTo(result.qtyDiff()));
    }

    @Test
    void blocksWhenNoReceiptPosted() {
        ApMatchPolicy.Result result = ApMatchPolicy.evaluate(input("10", "100", "0", "0"));

        assertEquals("NO_RECEIPT", result.status());
    }

    @Test
    void blocksWhenMaterialNotOnPurchaseOrder() {
        ApMatchPolicy.Input in = new ApMatchPolicy.Input(
                null, false, null, null, null,
                new BigDecimal("10"), null, new BigDecimal("100"));

        ApMatchPolicy.Result result = ApMatchPolicy.evaluate(in);

        assertEquals("NO_PO_LINE", result.status());
    }

    @Test
    void roundsAmountDifferenceToTwoDecimals() {
        ApMatchPolicy.Result result = ApMatchPolicy.evaluate(input("3", "100.335", "50", "0"));

        assertEquals(0, new BigDecimal("1.01").compareTo(result.amountDiff()));
    }

    @Test
    void invoiceStatusPrefersBlockingOverPriceVariance() {
        ApMatchPolicy.Result matched = new ApMatchPolicy.Result("MATCHED", null, null, null, null);
        ApMatchPolicy.Result variance = new ApMatchPolicy.Result("PRICE_VARIANCE", null, null, null, null);
        ApMatchPolicy.Result blocked = new ApMatchPolicy.Result("QTY_OVER", null, null, null, null);

        assertEquals("MATCHED", ApMatchPolicy.invoiceStatus(List.of(matched)));
        assertEquals("VARIANCE", ApMatchPolicy.invoiceStatus(List.of(matched, variance)));
        assertEquals("EXCEPTION", ApMatchPolicy.invoiceStatus(List.of(variance, blocked)));
    }
}
