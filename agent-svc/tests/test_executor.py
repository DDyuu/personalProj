from app.semantic.executor import enforce_limit, rows_to_payload


def test_appends_limit_when_absent() -> None:
    out = enforce_limit("SELECT a FROM sem.v_x", 100)

    assert "LIMIT 100" in out


def test_caps_existing_limit() -> None:
    out = enforce_limit("SELECT a FROM sem.v_x LIMIT 99999", 100)

    assert "LIMIT 100" in out
    assert "99999" not in out


def test_keeps_smaller_existing_limit() -> None:
    out = enforce_limit("SELECT a FROM sem.v_x LIMIT 5", 100)

    assert "LIMIT 5" in out


def test_rows_to_payload_keeps_column_order() -> None:
    rows = rows_to_payload(["a", "b"], [(1, "x"), (2, "y")])

    assert rows == [{"a": 1, "b": "x"}, {"a": 2, "b": "y"}]
