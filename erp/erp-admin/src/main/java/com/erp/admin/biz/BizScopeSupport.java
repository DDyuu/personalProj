package com.erp.admin.biz;

import com.erp.admin.security.DataScopeResolver;
import com.erp.admin.security.LoginUser;
import com.erp.admin.security.UserMapper;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.Authentication;
import org.springframework.stereotype.Component;
import org.springframework.web.server.ResponseStatusException;

import java.util.List;
import java.util.Map;

@Component
public class BizScopeSupport {

    private final DataScopeResolver dataScopeResolver;
    private final UserMapper userMapper;

    public BizScopeSupport(DataScopeResolver dataScopeResolver, UserMapper userMapper) {
        this.dataScopeResolver = dataScopeResolver;
        this.userMapper = userMapper;
    }

    public LoginUser currentUser(Authentication authentication) {
        if (authentication == null || authentication.getPrincipal() == null) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "未登录");
        }
        Long userId = (Long) authentication.getPrincipal();
        Map<String, Object> row = userMapper.findById(userId);
        if (row == null) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "用户不存在");
        }
        Long deptId = row.get("dept_id") == null ? null : ((Number) row.get("dept_id")).longValue();
        return dataScopeResolver.resolve(userId,
                String.valueOf(row.get("user_name")),
                String.valueOf(row.get("nick_name")), deptId);
    }

    /** all -> null（不加谓词）；dept -> deptIds（可能为空，服务层需按拒绝处理）。 */
    public List<Long> scope(LoginUser user) {
        return "all".equals(user.dataScope()) ? null : user.deptIds();
    }
}
