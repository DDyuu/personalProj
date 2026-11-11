"""文档转文本。能力分级：文本直通 / PDF 文本层 / 本地 OCR。

不接云 OCR：PaddleOCR 与 pypdf 都是可选依赖，缺失时返回可操作错误，
由前端引导用户粘贴文本或改用文本层 PDF。
"""

from __future__ import annotations

import base64
import io
from dataclasses import dataclass
from pathlib import Path


class UnsupportedDocument(ValueError):
    """当前环境无法把该文档转成文本。"""


@dataclass
class TextDoc:
    text: str
    mode: str  # text | pdf-text | ocr


TEXT_SUFFIXES = {".txt", ".md", ".csv"}
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}


def extract_text(file_name: str, content_type: str, content_b64: str) -> TextDoc:
    raw = _decode(content_b64)
    suffix = Path(file_name or "").suffix.lower()
    content_type = (content_type or "").lower()

    if content_type.startswith("text/") or suffix in TEXT_SUFFIXES:
        text = raw.decode("utf-8", errors="replace").strip()
        if not text:
            raise UnsupportedDocument("文本内容为空")
        return TextDoc(text=text, mode="text")

    if content_type == "application/pdf" or suffix == ".pdf":
        return TextDoc(text=_pdf_text(raw), mode="pdf-text")

    if content_type.startswith("image/") or suffix in IMAGE_SUFFIXES:
        return TextDoc(text=_ocr_image(raw), mode="ocr")

    raise UnsupportedDocument(f"不支持的文件类型：{suffix or content_type}")


def _decode(content_b64: str) -> bytes:
    try:
        return base64.b64decode(content_b64 or "", validate=True)
    except Exception as exc:
        raise UnsupportedDocument("文件内容不是合法 base64") from exc


def _pdf_text(raw: bytes) -> str:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise UnsupportedDocument("PDF 解析组件未安装，请粘贴文本或使用 .txt 样本") from exc
    try:
        reader = PdfReader(io.BytesIO(raw))
        text = "\n".join((page.extract_text() or "") for page in reader.pages).strip()
    except Exception as exc:
        raise UnsupportedDocument("PDF 解析失败，请改用文本粘贴") from exc
    if not text:
        raise UnsupportedDocument("PDF 没有文本层，请粘贴文本或使用清晰图片 OCR")
    return text


def _ocr_image(raw: bytes) -> str:
    try:
        import numpy as np
        from PIL import Image
        from paddleocr import PaddleOCR
    except ImportError as exc:
        raise UnsupportedDocument("图片 OCR 未启用（缺少 paddleocr/Pillow），请粘贴文本") from exc
    try:
        image = Image.open(io.BytesIO(raw)).convert("RGB")
        engine = _engine(PaddleOCR)
        result = engine.ocr(np.array(image), cls=True) or []
    except Exception as exc:
        raise UnsupportedDocument("图片 OCR 失败，请换清晰图片或粘贴文本") from exc
    lines = [item[1][0] for page in result for item in (page or []) if item and item[1]]
    text = "\n".join(lines).strip()
    if not text:
        raise UnsupportedDocument("图片中未识别到文字，请换清晰图片或粘贴文本")
    return text


_ENGINE = None


def _engine(factory):
    global _ENGINE
    if _ENGINE is None:
        _ENGINE = factory(use_angle_cls=True, lang="ch", show_log=False)
    return _ENGINE
