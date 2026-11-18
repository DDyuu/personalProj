package com.erp.admin.security;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

import java.util.List;
import java.util.Map;

@Repository
public class UserMapper {

    private final JdbcTemplate jdbc;

    public UserMapper(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    public Map<String, Object> findByUserName(String userName) {
        List<Map<String, Object>> rows = jdbc.queryForList(
                "SELECT user_id, user_name, nick_name, password, dept_id "
                        + "FROM erp.sys_user WHERE user_name = ? AND status = '0' AND del_flag = '0'",
                userName);
        return rows.isEmpty() ? null : rows.get(0);
    }

    public Map<String, Object> findById(Long userId) {
        List<Map<String, Object>> rows = jdbc.queryForList(
                "SELECT user_id, user_name, nick_name, dept_id "
                        + "FROM erp.sys_user WHERE user_id = ? AND status = '0' AND del_flag = '0'",
                userId);
        return rows.isEmpty() ? null : rows.get(0);
    }

    public List<String> findRoleScopes(Long userId) {
        return jdbc.queryForList(
                "SELECT r.data_scope FROM erp.sys_role r "
                        + "JOIN erp.sys_user_role ur ON ur.role_id = r.role_id "
                        + "WHERE ur.user_id = ? AND r.status = '0' AND r.del_flag = '0'",
                String.class, userId);
    }

    public List<String> findRoleKeys(Long userId) {
        return jdbc.queryForList(
                "SELECT r.role_key FROM erp.sys_role r "
                        + "JOIN erp.sys_user_role ur ON ur.role_id = r.role_id "
                        + "WHERE ur.user_id = ? AND r.status = '0' AND r.del_flag = '0'",
                String.class, userId);
    }

    public List<Long> findRoleDeptIds(Long userId) {
        return jdbc.queryForList(
                "SELECT DISTINCT rd.dept_id FROM erp.sys_role_dept rd "
                        + "JOIN erp.sys_user_role ur ON ur.role_id = rd.role_id "
                        + "WHERE ur.user_id = ? ORDER BY rd.dept_id",
                Long.class, userId);
    }

    public List<Map<String, Object>> findAllUsers() {
        return jdbc.queryForList(
                "SELECT user_id, user_name, nick_name FROM erp.sys_user "
                        + "WHERE status = '0' AND del_flag = '0' ORDER BY user_id");
    }
}
