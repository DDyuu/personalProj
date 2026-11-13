package com.erp.admin.biz;

import com.erp.admin.security.LoginUser;
import com.erp.stock.query.StockQueryService;
import org.springframework.security.core.Authentication;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;

@RestController
@RequestMapping("/api/biz/stock")
public class BizStockController {

    private final StockQueryService stockQueryService;
    private final BizScopeSupport scopeSupport;

    public BizStockController(StockQueryService stockQueryService, BizScopeSupport scopeSupport) {
        this.stockQueryService = stockQueryService;
        this.scopeSupport = scopeSupport;
    }

    @GetMapping("/batches")
    public Map<String, Object> batches(@RequestParam(value = "keyword", required = false) String keyword,
                                       @RequestParam(value = "warehouseCode", required = false) String warehouseCode,
                                       @RequestParam(value = "limit", defaultValue = "100") int limit,
                                       Authentication authentication) {
        LoginUser user = scopeSupport.currentUser(authentication);
        return Map.of("items", stockQueryService.batches(
                keyword, warehouseCode, limit, scopeSupport.scope(user)));
    }

    @GetMapping("/movements")
    public Map<String, Object> movements(@RequestParam(value = "keyword", required = false) String keyword,
                                         @RequestParam(value = "moveType", required = false) String moveType,
                                         @RequestParam(value = "limit", defaultValue = "100") int limit,
                                         Authentication authentication) {
        LoginUser user = scopeSupport.currentUser(authentication);
        return Map.of("items", stockQueryService.movements(
                keyword, moveType, limit, scopeSupport.scope(user)));
    }

    @GetMapping("/summary")
    public StockQueryService.StockSummary summary(Authentication authentication) {
        LoginUser user = scopeSupport.currentUser(authentication);
        return stockQueryService.summary(scopeSupport.scope(user));
    }
}
