package com.erp.agent.security;

import java.util.List;

public class DeptScopeStrategy implements DataScopeStrategy<Long> {

    @Override
    public String column() {
        return "dept_id";
    }

    @Override
    public ScopeClause build(List<Long> allowedValues) {
        if (allowedValues == null || allowedValues.isEmpty()) {
            return ScopeClause.denyAll();
        }
        return new ScopeClause(column(), List.copyOf(allowedValues),
                column() + " IN (:scopeValues)");
    }
}
