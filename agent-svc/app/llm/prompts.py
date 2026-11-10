"""Prompt 构造。技能包内容直接内联，避免运行时读文件带来的部署差异。"""

from pathlib import Path

SKILL_PATH = Path(__file__).resolve().parent.parent / "skills" / "nl2sql" / "SKILL.md"


def _skill_text() -> str:
    try:
        return SKILL_PATH.read_text(encoding="utf-8")
    except OSError:
        return "只允许 SELECT；只能引用 sem 表；无法回答时输出 UNSUPPORTED。"


def build_schema_prompt(question: str, schema_text: str) -> str:
    return (
        f"{_skill_text()}\n\n"
        f"## 可用 schema\n{schema_text}\n\n"
        f"## 用户问题\n{question}\n\n"
        f"## SQL\n"
    )


def build_repair_prompt(question: str, schema_text: str, bad_sql: str, error: str) -> str:
    return (
        f"{_skill_text()}\n\n"
        f"## 可用 schema\n{schema_text}\n\n"
        f"## 用户问题\n{question}\n\n"
        f"## 上一次生成的 SQL（未通过校验）\n{bad_sql}\n\n"
        f"## 校验错误\n{error}\n\n"
        f"请修正后重新只输出 SQL。\n"
    )
