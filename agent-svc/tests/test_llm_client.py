import pytest

from app.llm.client import FakeLLM, build_llm


def test_fake_llm_returns_scripted_replies_in_order() -> None:
    llm = FakeLLM(["SELECT 1", "SELECT 2"])

    assert llm.complete("q") == "SELECT 1"
    assert llm.complete("q") == "SELECT 2"


def test_fake_llm_repeats_last_reply_when_exhausted() -> None:
    llm = FakeLLM(["SELECT 1"])

    assert llm.complete("q") == "SELECT 1"
    assert llm.complete("q") == "SELECT 1"


def test_build_llm_falls_back_to_fake_without_configuration() -> None:
    llm = build_llm(base_url="", api_key="", model="x", timeout_seconds=5)

    assert isinstance(llm, FakeLLM)


def test_fake_llm_strips_markdown_fence() -> None:
    llm = FakeLLM(["```sql\nSELECT 1\n```"])

    assert llm.complete("q") == "SELECT 1"
