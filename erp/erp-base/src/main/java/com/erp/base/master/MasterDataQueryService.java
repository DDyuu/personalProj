package com.erp.base.master;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

import java.util.ArrayList;
import java.util.List;

@Service
public class MasterDataQueryService {

    private final JdbcTemplate jdbc;

    public MasterDataQueryService(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    public record Option(long id, String code, String name) {
    }

    public record MaterialOption(long id, String code, String name, String spec, String unit) {
    }

    public record Filter(String sql, List<Object> args) {
    }

    public List<Option> suppliers() {
        return jdbc.query(
                "SELECT id, code, name FROM erp.md_supplier WHERE status = 'ACTIVE' ORDER BY code",
                (rs, i) -> new Option(rs.getLong("id"), rs.getString("code"),
                        rs.getString("name")));
    }

    public List<Option> warehouses() {
        return jdbc.query(
                "SELECT id, code, name FROM erp.md_warehouse WHERE status = 'ACTIVE' ORDER BY code",
                (rs, i) -> new Option(rs.getLong("id"), rs.getString("code"),
                        rs.getString("name")));
    }

    public List<MaterialOption> materials(String keyword) {
        Filter filter = materialFilter(keyword);
        return jdbc.query(
                "SELECT id, code, name, spec, unit FROM erp.md_material WHERE status = 'ACTIVE'"
                        + filter.sql() + " ORDER BY code LIMIT 50",
                (rs, i) -> new MaterialOption(rs.getLong("id"), rs.getString("code"),
                        rs.getString("name"), rs.getString("spec"), rs.getString("unit")),
                filter.args().toArray());
    }

    public static Filter materialFilter(String keyword) {
        StringBuilder sql = new StringBuilder();
        List<Object> args = new ArrayList<>();
        if (keyword != null && !keyword.isBlank()) {
            sql.append(" AND (code ILIKE ? OR name ILIKE ?)");
            String like = "%" + keyword.trim() + "%";
            args.add(like);
            args.add(like);
        }
        return new Filter(sql.toString(), args);
    }
}
