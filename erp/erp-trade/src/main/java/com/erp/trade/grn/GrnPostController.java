package com.erp.trade.grn;

import com.erp.common.security.Permissions;
import com.erp.common.security.RequirePermission;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/grn")
public class GrnPostController {

    private final GrnPostService service;

    public GrnPostController(GrnPostService service) {
        this.service = service;
    }

    @PostMapping("/{id}/post")
    @RequirePermission(Permissions.GRN_POST)
    @ResponseStatus(HttpStatus.NO_CONTENT)
    public void post(@PathVariable("id") long id) {
        service.post(id);
    }
}
