"""抽取 Prompt：Skill 包 + 文档正文。"""

from __future__ import annotations

from pathlib import Path

SKILL_PATH = Path(__file__).resolve().parent.parent / "skills" / "doc_extraction" / "SKILL.md"


def build_prompt(document_text: str) -> str:
    skill = SKILL_PATH.read_text(encoding="utf-8")
    return f"""{skill}

请严格按上面的 Schema 抽取下面这份单据。只输出 JSON 对象，不要输出解释或 Markdown 代码围栏。
<document>
{document_text[:8000]}
</document>
"""
