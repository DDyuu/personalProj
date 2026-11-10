package com.erp.agent.security;

import java.util.List;

/**
 * 行级数据权限策略。新增业务域时实现本接口即可，不修改 SQL 改写主体。
 *
 * @param <T> 作用列的值类型。部门维度是 bigint，仓库维度是 varchar，故用泛型而非统一 Long。
 */
public interface DataScopeStrategy<T> {

    String column();

    ScopeClause build(List<T> allowedValues);
}
