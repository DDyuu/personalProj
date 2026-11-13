package com.erp.admin.biz;

import com.erp.base.master.MasterDataQueryService;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;

@RestController
@RequestMapping("/api/biz/master")
public class BizMasterDataController {

    private final MasterDataQueryService masterDataQueryService;

    public BizMasterDataController(MasterDataQueryService masterDataQueryService) {
        this.masterDataQueryService = masterDataQueryService;
    }

    @GetMapping("/suppliers")
    public Map<String, Object> suppliers() {
        return Map.of("items", masterDataQueryService.suppliers());
    }

    @GetMapping("/warehouses")
    public Map<String, Object> warehouses() {
        return Map.of("items", masterDataQueryService.warehouses());
    }

    @GetMapping("/materials")
    public Map<String, Object> materials(
            @RequestParam(value = "keyword", required = false) String keyword) {
        return Map.of("items", masterDataQueryService.materials(keyword));
    }
}
