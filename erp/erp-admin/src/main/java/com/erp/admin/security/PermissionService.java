package com.erp.admin.security;

import org.springframework.stereotype.Service;

import java.util.List;

@Service
public class PermissionService {

    private final PermissionRepository permissionRepository;
    private final UserMapper userMapper;

    public PermissionService(PermissionRepository permissionRepository,
                             UserMapper userMapper) {
        this.permissionRepository = permissionRepository;
        this.userMapper = userMapper;
    }

    public boolean has(long userId, String code) {
        if (code == null || code.isBlank()) {
            return false;
        }
        return permissionRepository.findCodesByUserId(userId).contains(code);
    }

    public List<String> permissionsOf(long userId) {
        return permissionRepository.findCodesByUserId(userId);
    }

    public List<String> rolesOf(long userId) {
        return userMapper.findRoleKeys(userId);
    }
}
