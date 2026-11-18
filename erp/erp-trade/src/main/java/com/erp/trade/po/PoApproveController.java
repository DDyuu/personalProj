package com.erp.trade.po;

import com.erp.common.security.Permissions;
import com.erp.common.security.RequirePermission;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/po")
public class PoApproveController {

    private final PoApproveService service;

    public PoApproveController(PoApproveService service) {
        this.service = service;
    }

    @PostMapping("/{id}/approve")
    @RequirePermission(Permissions.PO_APPROVE)
    @ResponseStatus(HttpStatus.NO_CONTENT)
    public void approve(@PathVariable("id") long id) {
        service.approve(id);
    }
}
