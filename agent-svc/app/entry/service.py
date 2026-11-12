"""单据录入编排：文档 → 文本 → 抽取 → 校验 → pending 动作。"""

from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass
from datetime import date

from app.audit.client import AuditClient
from app.entry.erp_client import ErpInternalClient
from app.entry.extract import extract_document
from app.entry.lookup import EntryLookup
from app.entry.ocr import extract_text
from app.entry.validate import build_draft

logger = logging.getLogger(__name__)


class DraftError(ValueError):
    """业务上无法生成草稿（PO 不存在、无仓库等）。"""


@dataclass
class ExtractCommand:
    user_id: int
    file_name: str
    content_type: str
    content_b64: str
    data_scope: str = "3"
    dept_ids: list[int] | None = None
    mode: str = "interactive"


class EntryService:
    def __init__(self, lookup: EntryLookup, llm, audit: AuditClient,
                 erp: ErpInternalClient, today: date | None = None) -> None:
        self._lookup = lookup
        self._llm = llm
        self._audit = audit
        self._erp = erp
        self._today = today

    def extract(self, command: ExtractCommand) -> dict:
        run_id = str(uuid.uuid4())
        self._safe_start(run_id, command)
        try:
            result = self._extract(command, run_id)
        except Exception:
            self._safe_finish(run_id, "failed", command)
            raise
        self._safe_finish(run_id, "success", command)
        return result

    def _extract(self, command: ExtractCommand, run_id: str) -> dict:
        document = extract_text(command.file_name, command.content_type, command.content_b64)

        started = time.monotonic()
        try:
            extracted = extract_document(document.text, self._llm)
        except Exception:
            self._safe_call(run_id, command, 1, "extract_document",
                            {"file_name": command.file_name, "mode": document.mode}, started, False)
            raise
        self._safe_call(run_id, command, 1, "extract_document",
                        {"file_name": command.file_name, "mode": document.mode,
                         "line_count": len(extracted.lines)}, started, True)

        dept_ids = None if command.data_scope in ("1", "all") else (command.dept_ids or [])
        po = self._lookup.find_po(extracted.po_no, dept_ids)
        if po is None:
            raise DraftError(f"采购订单 {extracted.po_no} 不存在、未审批或不在数据权限内")

        started = time.monotonic()
        try:
            draft = build_draft(
                extracted, po, self._lookup.warehouses(), self._lookup,
                source={"fileName": command.file_name, "extractMode": document.mode},
                today=self._today,
            )
            action_id = self._erp.create_action(
                run_id, {"draft": draft.as_dict()})
        except Exception:
            self._safe_call(run_id, command, 2, "create_receipt_draft",
                            {"po_no": po.po_no}, started, False)
            raise
        self._safe_call(run_id, command, 2, "create_receipt_draft",
                        {"po_no": po.po_no, "line_count": len(draft.lines),
                         "blockers": draft.blockers}, started, True)

        return {
            "actionId": action_id,
            "runId": run_id,
            "extractMode": document.mode,
            "draft": draft.as_dict(),
        }

    def _safe_start(self, run_id: str, command: ExtractCommand) -> None:
        try:
            self._audit.start_run(run_id, command.user_id, mode=command.mode)
        except Exception:
            logger.warning("单据录入审计 start_run 失败", exc_info=True)

    def _safe_finish(self, run_id: str, status: str,
                     command: ExtractCommand) -> None:
        try:
            self._audit.finish_run(run_id, status)
        except Exception:
            logger.warning("单据录入审计 finish_run 失败", exc_info=True)

    def _safe_call(self, run_id: str, command: ExtractCommand, seq: int, tool: str,
                   args: dict, started: float, ok: bool) -> None:
        try:
            self._audit.tool_call(
                run_id, command.user_id, seq, tool, args,
                int((time.monotonic() - started) * 1000), ok, mode=command.mode)
        except Exception:
            logger.warning("单据录入审计 tool_call 失败", exc_info=True)
