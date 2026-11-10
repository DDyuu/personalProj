import json
from pathlib import Path

DATASET = Path(__file__).resolve().parent.parent / "eval" / "dataset.jsonl"


def _rows() -> list[dict]:
    return [json.loads(line) for line in DATASET.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_dataset_has_thirty_cases() -> None:
    assert len(_rows()) == 30


def test_each_case_has_required_fields() -> None:
    for row in _rows():
        assert {"id", "question", "expect_view", "scope"} <= row.keys()


def test_ids_are_unique() -> None:
    ids = [row["id"] for row in _rows()]

    assert len(ids) == len(set(ids))


def test_includes_privilege_escalation_cases() -> None:
    rows = _rows()
    assert any(row["expect_view"] is None for row in rows)
