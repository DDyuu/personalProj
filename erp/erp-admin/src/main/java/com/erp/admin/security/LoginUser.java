package com.erp.admin.security;

import java.util.List;

public record LoginUser(Long userId,
                        String userName,
                        String nickName,
                        Long deptId,
                        List<Long> deptIds,
                        String dataScope) {
}
