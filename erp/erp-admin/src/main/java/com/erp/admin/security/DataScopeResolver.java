package com.erp.admin.security;

import org.springframework.stereotype.Component;

import java.util.ArrayList;
import java.util.List;

/**
 * 把 RuoYi 的 data_scope 语义翻译成本项目使用的 (dataScope, deptIds)。
 * 多角色取并集；任一角色为 1（全部数据），则整体视为全量。
 */
@Component
public class DataScopeResolver {

    private final UserMapper userMapper;

    public DataScopeResolver(UserMapper userMapper) {
        this.userMapper = userMapper;
    }

    public LoginUser resolve(Long userId, String userName, String nickName, Long deptId) {
        List<String> scopes = userMapper.findRoleScopes(userId);

        if (scopes.contains("1")) {
            return new LoginUser(userId, userName, nickName, deptId, null, "all");
        }

        List<Long> deptIds = new ArrayList<>();
        for (String scope : scopes) {
            if ("2".equals(scope)) {
                deptIds.addAll(userMapper.findRoleDeptIds(userId));
            } else if ("3".equals(scope) || "5".equals(scope)) {
                if (deptId != null) {
                    deptIds.add(deptId);
                }
            }
        }

        List<Long> distinct = deptIds.stream().distinct().toList();
        return new LoginUser(userId, userName, nickName, deptId, distinct, "dept");
    }
}
