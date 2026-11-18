package com.erp.admin.security;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

import java.util.List;
import java.util.Optional;

@Repository
public class PermissionRepository {

    public record PermissionRule(String code,
                                 String riskLevel,
                                 boolean approvalRequired,
                                 boolean adminOnly) {
    }

    private final JdbcTemplate jdbc;

    public PermissionRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    public List<String> findCodesByUserId(long userId) {
        return jdbc.queryForList(
                "SELECT DISTINCT p.code FROM erp.sys_permission p "
                        + "JOIN erp.sys_role_permission rp ON rp.permission_code = p.code "
                        + "JOIN erp.sys_role r ON r.role_id = rp.role_id "
                        + "JOIN erp.sys_user_role ur ON ur.role_id = r.role_id "
                        + "WHERE ur.user_id = ? AND r.status = '0' AND r.del_flag = '0'",
                String.class, userId);
    }

    public Optional<PermissionRule> findRule(String code) {
        List<PermissionRule> rows = jdbc.query(
                "SELECT code, risk_level, approval_required, admin_only "
                        + "FROM erp.sys_permission WHERE code = ?",
                (rs, index) -> new PermissionRule(
                        rs.getString("code"),
                        rs.getString("risk_level"),
                        rs.getBoolean("approval_required"),
                        rs.getBoolean("admin_only")),
                code);
        return rows.isEmpty() ? Optional.empty() : Optional.of(rows.get(0));
    }
}
