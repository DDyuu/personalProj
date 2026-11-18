package com.erp.admin.security;

import org.springframework.http.HttpStatus;
import org.springframework.security.core.Authentication;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

import java.util.List;
import java.util.Map;

@RestController
@RequestMapping("/api/auth")
public class AuthController {

    private final UserMapper userMapper;
    private final DataScopeResolver dataScopeResolver;
    private final JwtService jwtService;
    private final PasswordEncoder passwordEncoder;
    private final PermissionService permissionService;

    public AuthController(UserMapper userMapper,
                          DataScopeResolver dataScopeResolver,
                          JwtService jwtService,
                          PasswordEncoder passwordEncoder,
                          PermissionService permissionService) {
        this.userMapper = userMapper;
        this.dataScopeResolver = dataScopeResolver;
        this.jwtService = jwtService;
        this.passwordEncoder = passwordEncoder;
        this.permissionService = permissionService;
    }

    public record LoginRequest(String username, String password) {
    }

    public record LoginResponse(String token, Long userId, String userName,
                                String nickName, Long deptId,
                                List<Long> deptIds, String dataScope,
                                List<String> roles, List<String> permissions) {
    }

    @PostMapping("/login")
    public LoginResponse login(@RequestBody LoginRequest request) {
        Map<String, Object> row = userMapper.findByUserName(request.username());
        if (row == null || !passwordEncoder.matches(request.password(),
                String.valueOf(row.get("password")))) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "用户名或密码错误");
        }

        Long userId = ((Number) row.get("user_id")).longValue();
        Long deptId = row.get("dept_id") == null ? null : ((Number) row.get("dept_id")).longValue();
        String nickName = String.valueOf(row.get("nick_name"));

        LoginUser user = dataScopeResolver.resolve(userId, request.username(), nickName, deptId);
        String token = jwtService.issue(userId, request.username());

        return new LoginResponse(token, user.userId(), user.userName(), user.nickName(),
                user.deptId(), user.deptIds(), user.dataScope(),
                permissionService.rolesOf(userId), permissionService.permissionsOf(userId));
    }

    @GetMapping("/me")
    public LoginResponse me(Authentication authentication) {
        Long userId = (Long) authentication.getPrincipal();
        Map<String, Object> row = userMapper.findById(userId);
        if (row == null) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "用户不存在");
        }

        Long deptId = row.get("dept_id") == null ? null : ((Number) row.get("dept_id")).longValue();
        String userName = String.valueOf(row.get("user_name"));
        LoginUser user = dataScopeResolver.resolve(userId, userName,
                String.valueOf(row.get("nick_name")), deptId);

        return new LoginResponse(null, user.userId(), user.userName(), user.nickName(),
                user.deptId(), user.deptIds(), user.dataScope(),
                permissionService.rolesOf(userId), permissionService.permissionsOf(userId));
    }
}
