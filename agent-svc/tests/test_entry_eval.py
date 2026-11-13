"""M4 单据录入离线评测的准入测试。

阈值口径：解析成功率、PO 命中率、物料匹配率、分级一致率均要求 100%，
任一不达标 main() 返回非 0；这里直接断言退出码为 0。
"""

from eval.run_entry_eval import main


def test_entry_eval_all_cases_pass() -> None:
    assert main([]) == 0
