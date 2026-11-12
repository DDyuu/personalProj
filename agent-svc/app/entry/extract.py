"""结构化抽取：解析失败时把错误回喂模型，最多重试一次。"""

from __future__ import annotations

from app.entry.prompt import build_prompt
from app.entry.schema import (ExtractedDoc, ExtractionError, PartialExtraction,
                              parse_extraction, parse_extraction_partial)


def extract_document(document_text: str, llm, max_attempts: int = 2) -> ExtractedDoc:
    if not document_text or not document_text.strip():
        raise ExtractionError("文档正文为空")
    prompt = build_prompt(document_text)
    last_error = ""
    for attempt in range(max_attempts):
        query = prompt if attempt == 0 else (
            prompt + f"\n\n上一次输出无法解析：{last_error}\n请修正后只输出 JSON 对象。"
        )
        raw = llm.complete(query)
        try:
            return parse_extraction(raw)
        except ExtractionError as exc:
            last_error = str(exc)
    raise ExtractionError(f"结构化抽取失败：{last_error}")


def extract_document_partial(document_text: str, llm) -> PartialExtraction:
    """对话录入用的宽松抽取：JSON 解析失败也返回空结果，转为手填。"""
    if not document_text or not document_text.strip():
        raise ExtractionError("文档正文为空")
    raw = llm.complete(build_prompt(document_text))
    try:
        return parse_extraction_partial(raw)
    except ExtractionError:
        return PartialExtraction(errors=["parse_failed"], raw=raw)
