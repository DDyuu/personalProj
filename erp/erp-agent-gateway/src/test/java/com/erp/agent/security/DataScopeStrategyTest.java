package com.erp.agent.security;

import org.junit.jupiter.api.Test;

import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;

class DataScopeStrategyTest {

    @Test
    void deptStrategyShouldProduceInClause() {
        DataScopeStrategy<Long> strategy = new DeptScopeStrategy();
        ScopeClause clause = strategy.build(List.of(1L, 2L, 3L));

        assertThat(clause.column()).isEqualTo("dept_id");
        assertThat(clause.values()).isEqualTo(List.of(1L, 2L, 3L));
        assertThat(clause.sqlFragment()).isEqualTo("dept_id IN (:scopeValues)");
    }

    @Test
    void warehouseStrategyShouldAcceptStringValues() {
        DataScopeStrategy<String> strategy = new WarehouseScopeStrategy();
        ScopeClause clause = strategy.build(List.of("W-01", "W-02"));

        assertThat(clause.column()).isEqualTo("warehouse_code");
        assertThat(clause.values()).isEqualTo(List.of("W-01", "W-02"));
        assertThat(clause.sqlFragment()).isEqualTo("warehouse_code IN (:scopeValues)");
    }

    @Test
    void emptyScopeShouldDenyAll() {
        DataScopeStrategy<String> strategy = new WarehouseScopeStrategy();
        ScopeClause clause = strategy.build(List.of());

        assertThat(clause.sqlFragment()).isEqualTo("1 = 0");
        assertThat(clause.values()).isEmpty();
    }

    @Test
    void nullScopeShouldAlsoDenyAll() {
        DataScopeStrategy<Long> strategy = new DeptScopeStrategy();
        ScopeClause clause = strategy.build(null);

        assertThat(clause.sqlFragment()).isEqualTo("1 = 0");
    }

    @Test
    void strategyShouldDeclareSupportedColumn() {
        assertThat(new WarehouseScopeStrategy().column()).isEqualTo("warehouse_code");
        assertThat(new DeptScopeStrategy().column()).isEqualTo("dept_id");
    }
}
