package com.erp.agent.security;

import java.util.List;

/**
 * 行级权限的 SQL 片段描述。占位符统一为 :scopeValues，由 SQL 改写器替换为参数绑定。
 * values 使用 List<?> 以同时承载 bigint 与 varchar 两类作用列。
 */
public record ScopeClause(String column, List<?> values, String sqlFragment) {

    public static ScopeClause denyAll() {
        return new ScopeClause(null, List.of(), "1 = 0");
    }
}
