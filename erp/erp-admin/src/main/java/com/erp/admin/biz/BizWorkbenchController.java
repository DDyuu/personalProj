package com.erp.admin.biz;

import com.erp.admin.security.LoginUser;
import org.springframework.security.core.Authentication;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/biz/workbench")
public class BizWorkbenchController {

    private final BizWorkbenchService workbenchService;
    private final BizScopeSupport scopeSupport;

    public BizWorkbenchController(BizWorkbenchService workbenchService,
                                  BizScopeSupport scopeSupport) {
        this.workbenchService = workbenchService;
        this.scopeSupport = scopeSupport;
    }

    @GetMapping("")
    public BizWorkbenchService.Workbench load(Authentication authentication) {
        LoginUser user = scopeSupport.currentUser(authentication);
        return workbenchService.load(scopeSupport.scope(user));
    }
}
