package com.erp.admin.biz;

import com.erp.admin.security.LoginUser;
import com.erp.trade.grn.GrnQueryService;
import org.springframework.security.core.Authentication;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;

@RestController
@RequestMapping("/api/biz/receipts")
public class BizReceiptController {

    private final GrnQueryService grnQueryService;
    private final BizScopeSupport scopeSupport;

    public BizReceiptController(GrnQueryService grnQueryService, BizScopeSupport scopeSupport) {
        this.grnQueryService = grnQueryService;
        this.scopeSupport = scopeSupport;
    }

    @GetMapping("")
    public Map<String, Object> list(@RequestParam(value = "status", required = false) String status,
                                    @RequestParam(value = "keyword", required = false) String keyword,
                                    @RequestParam(value = "limit", defaultValue = "50") int limit,
                                    @RequestParam(value = "offset", defaultValue = "0") int offset,
                                    Authentication authentication) {
        LoginUser user = scopeSupport.currentUser(authentication);
        GrnQueryService.Page<GrnQueryService.GrnRow> page = grnQueryService.list(
                status, keyword, limit, offset, scopeSupport.scope(user));
        return Map.of("items", page.items(), "total", page.total());
    }

    @GetMapping("/{id}")
    public GrnQueryService.GrnDetail detail(@PathVariable("id") long id,
                                            Authentication authentication) {
        LoginUser user = scopeSupport.currentUser(authentication);
        return grnQueryService.detail(id, scopeSupport.scope(user));
    }
}
