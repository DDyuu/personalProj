package com.erp.admin.biz;

import com.erp.admin.security.LoginUser;
import com.erp.common.security.Permissions;
import com.erp.common.security.RequirePermission;
import com.erp.trade.grn.GrnQueryService;
import com.erp.trade.po.PoQueryService;
import org.springframework.security.core.Authentication;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;
import java.util.Map;

@RestController
@RequestMapping("/api/biz/purchase-orders")
public class BizPurchaseController {

    private final PoQueryService poQueryService;
    private final GrnQueryService grnQueryService;
    private final BizScopeSupport scopeSupport;

    public BizPurchaseController(PoQueryService poQueryService,
                                 GrnQueryService grnQueryService,
                                 BizScopeSupport scopeSupport) {
        this.poQueryService = poQueryService;
        this.grnQueryService = grnQueryService;
        this.scopeSupport = scopeSupport;
    }

    @GetMapping("")
    public Map<String, Object> list(@RequestParam(value = "status", required = false) String status,
                                    @RequestParam(value = "keyword", required = false) String keyword,
                                    @RequestParam(value = "supplierCode", required = false) String supplierCode,
                                    @RequestParam(value = "limit", defaultValue = "50") int limit,
                                    @RequestParam(value = "offset", defaultValue = "0") int offset,
                                    Authentication authentication) {
        LoginUser user = scopeSupport.currentUser(authentication);
        PoQueryService.Page<PoQueryService.PoRow> page = poQueryService.list(
                status, keyword, supplierCode, limit, offset, scopeSupport.scope(user));
        return Map.of("items", page.items(), "total", page.total());
    }

    @GetMapping("/{id}")
    public PoQueryService.PoDetail detail(@PathVariable("id") long id,
                                          Authentication authentication) {
        LoginUser user = scopeSupport.currentUser(authentication);
        return poQueryService.detail(id, scopeSupport.scope(user));
    }

    @PostMapping("")
    @RequirePermission(Permissions.PO_CREATE)
    public PoQueryService.PoDetail create(
            @RequestBody PoQueryService.CreatePoRequest request,
            Authentication authentication) {
        LoginUser user = scopeSupport.currentUser(authentication);
        return poQueryService.create(request, user.userId(), user.deptId());
    }

    @PostMapping("/{id}/receipts")
    @RequirePermission(Permissions.GRN_CREATE_DRAFT)
    public GrnQueryService.GrnDetail createReceipt(
            @PathVariable("id") long id,
            @RequestBody GrnQueryService.CreateGrnRequest request,
            Authentication authentication) {
        LoginUser user = scopeSupport.currentUser(authentication);
        List<Long> scope = scopeSupport.scope(user);
        return grnQueryService.createFromPo(id, request, user.userId(), scope);
    }
}
