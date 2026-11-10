package com.erp.agent.security;

import java.util.List;

/**
 * 仓库维度数据权限。warehouse_code 是 varchar，因此值类型为 String，
 * 不能与部门维度的 bigint 混用同一泛型实参。
 */
public class WarehouseScopeStrategy implements DataScopeStrategy<String> {

    @Override
    public String column() {
        return "warehouse_code";
    }

    @Override
    public ScopeClause build(List<String> allowedValues) {
        if (allowedValues == null || allowedValues.isEmpty()) {
            return ScopeClause.denyAll();
        }
        return new ScopeClause(column(), List.copyOf(allowedValues),
                column() + " IN (:scopeValues)");
    }
}
