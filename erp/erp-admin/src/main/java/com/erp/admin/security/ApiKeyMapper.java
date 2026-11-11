package com.erp.admin.security;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

import java.util.List;
import java.util.Map;

@Repository
public class ApiKeyMapper {

    private final JdbcTemplate jdbc;

    public ApiKeyMapper(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    public Map<String, Object> findActiveByHash(String keyHash) {
        List<Map<String, Object>> rows = jdbc.queryForList(
                "SELECT k.user_id, u.user_name, u.nick_name, u.dept_id "
                        + "FROM erp.sys_api_key k "
                        + "JOIN erp.sys_user u ON u.user_id = k.user_id "
                        + "WHERE k.key_hash = ? AND k.status = '0' "
                        + "AND u.status = '0' AND u.del_flag = '0'",
                keyHash);
        return rows.isEmpty() ? null : rows.get(0);
    }

    public void touch(String keyHash) {
        jdbc.update("UPDATE erp.sys_api_key SET last_used_at = now() WHERE key_hash = ?", keyHash);
    }
}
