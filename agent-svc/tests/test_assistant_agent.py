"""助手 Agent 测试：用脚本化 ChatModel 验证工具循环、历史与超时。"""

from __future__ import annotations

import time

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

from app.assistant.agent import run_assistant
from app.assistant.tools import AssistantDeps
from app.audit.client import AuditClient
from app.mcp.principal import Principal


class ScriptedChatModel(BaseChatModel):
    replies: list[AIMessage]
    delay: float = 0.0
    index: int = 0
    bound_tools: list[str] = Field(default_factory=list)
    seen: list[list[BaseMessage]] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools, *, tool_choice=None, **kwargs):
        self.bound_tools = [getattr(item, "name", str(item)) for item in tools]
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.seen.append(list(messages))
        if self.delay:
            time.sleep(self.delay)
        reply = self.replies[min(self.index, len(self.replies) - 1)]
        self.index += 1
        return ChatResult(generations=[ChatGeneration(message=reply)])


def _deps() -> AssistantDeps:
    return AssistantDeps(
        read_view=lambda *args: {"columns": ["po_no"],
                                 "rows": [{"po_no": "PO-1"}], "truncated": False},
        read_fixed=lambda *args: {"columns": ["grn_no"],
                                  "rows": [{"grn_no": "GRN-1"}], "truncated": False},
        match_material=lambda *args: {"rows": [], "row_count": 0},
        stock_movement=lambda *args: {"rows": [], "row_count": 0},
        search_policy=lambda *args: {"policies": [{
            "doc_code": "POL-AR-01", "section": "3.2",
            "content": "超期未到货需向供应商催货"}]},
        search_cases=lambda *args: {"cases": []},
    )


def _principal() -> Principal:
    return Principal(user_id=7, user_name="buyer",
                     dept_ids=[1, 2], data_scope="dept")


def _tool_call(name: str, args: dict, call_id: str) -> AIMessage:
    return AIMessage(content="", tool_calls=[{
        "name": name, "args": args, "id": call_id, "type": "tool_call"}])


def test_single_tool_then_answer():
    model = ScriptedChatModel(replies=[
        _tool_call("search_policy", {"query": "催货"}, "c1"),
        AIMessage(content="依据 POL-AR-01 3.2，应先向供应商催货。"),
    ])

    outcome = run_assistant(
        question="PO-1 超期了要怎么办",
        history=[],
        principal=_principal(),
        roles=["buyer"],
        run_id="run-1",
        model=model,
        deps=_deps(),
        audit=AuditClient("", ""),
        timeout=5,
    )

    assert outcome["status"] == "ok"
    assert "POL-AR-01" in outcome["answer"]
    assert [item["tool"] for item in outcome["tool_calls"]] == ["search_policy"]
    assert outcome["citations"][0]["ref"] == "POL-AR-01"


def test_multiple_tools_get_increasing_seq():
    model = ScriptedChatModel(replies=[
        _tool_call("get_purchase_order", {"po_no": "PO-1"}, "c1"),
        _tool_call("get_grn", {"grn_no": "GRN-1"}, "c2"),
        AIMessage(content="订单已创建，但还没有收货记录。"),
    ])

    outcome = run_assistant(
        question="PO-1 到货了吗",
        history=[],
        principal=_principal(),
        roles=["buyer"],
        run_id="run-2",
        model=model,
        deps=_deps(),
        audit=AuditClient("", ""),
        timeout=5,
    )

    assert outcome["status"] == "ok"
    assert [item["seq"] for item in outcome["tool_calls"]] == [1, 2]
    assert [item["tool"] for item in outcome["tool_calls"]] == [
        "get_purchase_order", "get_grn"]


def test_unknown_role_only_binds_policy_tool():
    model = ScriptedChatModel(replies=[AIMessage(content="没有找到相关制度。")])

    outcome = run_assistant(
        question="采购制度是什么",
        history=[],
        principal=_principal(),
        roles=["viewer"],
        run_id="run-3",
        model=model,
        deps=_deps(),
        audit=AuditClient("", ""),
        timeout=5,
    )

    assert outcome["status"] == "ok"
    assert model.bound_tools == ["search_policy"]


def test_history_is_passed_to_model():
    model = ScriptedChatModel(replies=[AIMessage(content="继续查询。")])
    history = [{"role": "user", "content": "上一轮问题"},
               {"role": "assistant", "content": "上一轮回答"}]

    run_assistant(
        question="继续",
        history=history,
        principal=_principal(),
        roles=["buyer"],
        run_id="run-4",
        model=model,
        deps=_deps(),
        audit=AuditClient("", ""),
        timeout=5,
    )

    texts = [message.content for message in model.seen[0]]
    assert "上一轮问题" in texts
    assert "上一轮回答" in texts


def test_timeout_returns_timeout_status():
    model = ScriptedChatModel(replies=[AIMessage(content="来不及")], delay=0.3)

    outcome = run_assistant(
        question="慢问题",
        history=[],
        principal=_principal(),
        roles=["buyer"],
        run_id="run-5",
        model=model,
        deps=_deps(),
        audit=AuditClient("", ""),
        timeout=0.05,
    )

    assert outcome["status"] == "timeout"
    assert outcome["error"]


def test_missing_model_returns_error():
    outcome = run_assistant(
        question="任意问题",
        history=[],
        principal=_principal(),
        roles=["buyer"],
        run_id="run-6",
        model=None,
        deps=_deps(),
        audit=AuditClient("", ""),
        timeout=5,
    )

    assert outcome["status"] == "error"
    assert "未配置模型" in outcome["error"]


def test_recursion_limit_returns_partial_answer(monkeypatch):
    class GraphRecursionError(Exception):
        pass

    class _LoopingAgent:
        def invoke(self, *_args, **_kwargs):
            raise GraphRecursionError("Recursion limit reached")

    monkeypatch.setattr("app.assistant.agent.create_react_agent",
                        lambda *args, **kwargs: _LoopingAgent())

    outcome = run_assistant(
        question="最近的采购单有哪些逾期风险？",
        history=[],
        principal=_principal(),
        roles=["buyer"],
        run_id="run-7",
        model=ScriptedChatModel(replies=[AIMessage(content="不会用到")]),
        deps=_deps(),
        audit=AuditClient("", ""),
        timeout=5,
    )

    assert outcome["status"] == "partial"
    assert "缩小问题范围" in outcome["answer"]
    assert outcome["error"] is None
