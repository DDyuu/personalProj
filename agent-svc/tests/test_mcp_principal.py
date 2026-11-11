import pytest

from app.mcp import principal as p


class _Resp:
    def __init__(self, status_code: int = 200) -> None:
        self.status_code = status_code

    def json(self) -> dict:
        return {"userId": 2, "userName": "buyer", "deptIds": [1, 2], "dataScope": "dept"}


class _Client:
    def __init__(self, resp: _Resp | None = None) -> None:
        self.resp = resp or _Resp()
        self.calls: list[dict] = []

    def post(self, url, json=None, headers=None):
        self.calls.append({"url": url, "json": json, "headers": headers})
        return self.resp


def test_rejects_empty_key() -> None:
    with pytest.raises(p.AuthError, match="缺少 API Key"):
        p.resolve_principal("", http=_Client())


def test_rejects_invalid_key() -> None:
    with pytest.raises(p.AuthError, match="无效"):
        p.resolve_principal("erp_not_exist", http=_Client(_Resp(status_code=401)))


def test_resolves_and_caches() -> None:
    p._cache.clear()
    client = _Client()

    first = p.resolve_principal("erp_demo_buyer_key_0001", http=client)
    second = p.resolve_principal("erp_demo_buyer_key_0001", http=client)

    assert first.user_id == 2
    assert first.dept_ids == [1, 2]
    assert first.data_scope == "dept"
    assert second is first
    assert len(client.calls) == 1
    assert client.calls[0]["url"].endswith("/internal/agent/mcp-principal")
    assert client.calls[0]["json"] == {"apiKey": "erp_demo_buyer_key_0001"}


def test_fails_closed_when_java_unavailable() -> None:
    p._cache.clear()

    with pytest.raises(p.AuthError, match="权限解析失败"):
        p.resolve_principal("erp_demo_admin_key_0001", http=_Client(_Resp(status_code=500)))


def test_extracts_bearer_and_header_key() -> None:
    assert p.extract_key("Bearer erp_x", "") == "erp_x"
    assert p.extract_key("", "erp_y") == "erp_y"
    assert p.extract_key("Bearer erp_x", "erp_y") == "erp_y"
    assert p.extract_key("Basic abc", "") == ""
