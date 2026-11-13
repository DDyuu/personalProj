"""Prompt 构造。技能包内容直接内联，避免运行时读文件带来的部署差异。"""

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

SKILL_PATH = Path(__file__).resolve().parent.parent / "skills" / "nl2sql" / "SKILL.md"


def _skill_text() -> str:
    try:
        return SKILL_PATH.read_text(encoding="utf-8")
    except OSError:
        return "只允许 SELECT；只能引用 sem 表；无法回答时输出 UNSUPPORTED。"


def _today_note() -> str:
    today = datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%Y-%m-%d")
    return (f"## 当前日期\n{today}（Asia/Shanghai）。"
            "“今年/上个月/最近 N 天”等相对时间一律以此为基准。")


def build_schema_prompt(question: str, schema_text: str) -> str:
    return (
        f"{_skill_text()}\n\n"
        f"## 可用 schema\n{schema_text}\n\n"
        f"{_today_note()}\n\n"
        f"## 用户问题\n{question}\n\n"
        f"## SQL\n"
    )


def build_repair_prompt(question: str, schema_text: str, bad_sql: str, error: str) -> str:
    return (
        f"{_skill_text()}\n\n"
        f"## 可用 schema\n{schema_text}\n\n"
        f"{_today_note()}\n\n"
        f"## 用户问题\n{question}\n\n"
        f"## 上一次生成的 SQL（未通过校验）\n{bad_sql}\n\n"
        f"## 校验错误\n{error}\n\n"
        f"请修正后重新只输出 SQL。\n"
    )
