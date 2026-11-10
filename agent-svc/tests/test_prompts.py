from app.llm.prompts import build_schema_prompt


def test_prompt_contains_skill_constraints() -> None:
    prompt = build_schema_prompt("库存有多少", "表 sem.v_inventory_batch（批次库存）")

    assert "只允许 SELECT" in prompt
    assert "UNSUPPORTED" in prompt


def test_prompt_contains_question_and_schema() -> None:
    prompt = build_schema_prompt("库存有多少", "表 sem.v_inventory_batch（批次库存）")

    assert "库存有多少" in prompt
    assert "v_inventory_batch" in prompt
