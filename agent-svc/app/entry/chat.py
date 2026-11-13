"""单据录入 HITL 对话状态机。

LLM 只负责把文档抽成结构化字段；缺失/歧义字段由这里逐项追问，
所有业务校验复用 build_draft，动作创建仍走 Java 内部接口。
会话由客户端携带，服务端每轮重新查 PO、重建草稿，不信任客户端推导字段。
"""

from __future__ import annotations

import logging
import re
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation

from app.audit.client import AuditClient
from app.entry.erp_client import ErpInternalClient
from app.entry.extract import extract_document_partial
from app.entry.lookup import EntryLookup
from app.entry.ocr import extract_text
from app.entry.schema import ExtractedDoc, ExtractedLine
from app.entry.service import ExtractCommand
from app.entry.validate import build_draft

logger = logging.getLogger(__name__)

MAX_LINES = 50
MAX_TEXT = 200
MAX_ANSWERS = 20
MAX_SESSION_ID = 64


class ChatSessionError(ValueError):
    """会话或答案不合法。"""


def _text(value, limit: int = MAX_TEXT) -> str:
    text = str(value or "").strip()
    if len(text) > limit:
        raise ChatSessionError("输入内容过长")
    return text


def _decimal(value) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        number = Decimal(str(value).replace(",", "").strip())
    except (InvalidOperation, ValueError) as exc:
        raise ChatSessionError(f"不是合法数字：{value}") from exc
    if number <= 0:
        raise ChatSessionError("数量必须大于 0")
    if number > Decimal("1000000000"):
        raise ChatSessionError("数量超出允许范围")
    return number


def normalize_date(value: str | None, today: date) -> str | None:
    if not value:
        return None
    raw = value.strip().replace("/", "-")
    parts = raw.split("-")
    if len(parts) != 3:
        return None
    try:
        return date(int(parts[0]), int(parts[1]), int(parts[2])).isoformat()
    except ValueError:
        return None


@dataclass
class ChatSession:
    session_id: str
    idempotency_key: str
    po_no: str = ""
    receipt_date: str | None = None
    warehouse_code: str | None = None
    lines: list[dict] = field(default_factory=list)
    answers: dict = field(default_factory=dict)
    question_ids: list[str] = field(default_factory=list)
    action_id: int | None = None
    extract_mode: str = "text"

    def to_dict(self) -> dict:
        return {
            "sessionId": self.session_id,
            "idempotencyKey": self.idempotency_key,
            "poNo": self.po_no,
            "receiptDate": self.receipt_date,
            "warehouseCode": self.warehouse_code,
            "lines": self.lines,
            "answers": self.answers,
            "questionIds": self.question_ids,
            "actionId": self.action_id,
            "extractMode": self.extract_mode,
        }

    @staticmethod
    def from_dict(data: dict | None) -> "ChatSession":
        if not isinstance(data, dict):
            raise ChatSessionError("缺少会话")
        session_id = _text(data.get("sessionId"), MAX_SESSION_ID)
        key = _text(data.get("idempotencyKey"), MAX_SESSION_ID)
        if not session_id or not key:
            raise ChatSessionError("会话标识缺失")

        raw_lines = data.get("lines") or []
        if not isinstance(raw_lines, list) or len(raw_lines) > MAX_LINES:
            raise ChatSessionError("行项目数量超出限制")
        lines: list[dict] = []
        for item in raw_lines:
            if not isinstance(item, dict):
                raise ChatSessionError("行项目格式错误")
            lines.append({
                "materialName": _text(item.get("materialName")),
                "qty": (float(_decimal(item.get("qty")))
                        if item.get("qty") not in (None, "") else None),
                "materialCode": _text(item.get("materialCode")) or None,
                "unitPrice": (float(_decimal(item.get("unitPrice")))
                              if item.get("unitPrice") not in (None, "") else None),
                "batchNo": _text(item.get("batchNo")) or None,
            })

        answers = data.get("answers") or {}
        if not isinstance(answers, dict) or len(answers) > MAX_ANSWERS:
            raise ChatSessionError("答案数量超出限制")
        question_ids = data.get("questionIds") or []
        if not isinstance(question_ids, list) or len(question_ids) > MAX_ANSWERS:
            raise ChatSessionError("问题列表格式错误")

        action_id = data.get("actionId")
        if action_id in (None, ""):
            action_id = None
        elif not isinstance(action_id, int):
            raise ChatSessionError("actionId 非法")

        return ChatSession(
            session_id=session_id,
            idempotency_key=key,
            po_no=_text(data.get("poNo"), 32),
            receipt_date=_text(data.get("receiptDate")) or None,
            warehouse_code=_text(data.get("warehouseCode"), 32) or None,
            lines=lines,
            answers={str(k): v for k, v in answers.items()},
            question_ids=[str(q) for q in question_ids],
            action_id=action_id,
            extract_mode=_text(data.get("extractMode")) or "text",
        )


def _question(qid: str, kind: str, prompt: str, **extra) -> dict:
    payload = {"id": qid, "kind": kind, "prompt": prompt}
    payload.update({key: value for key, value in extra.items() if value is not None})
    return payload


class EntryChatService:
    def __init__(self, lookup: EntryLookup, llm, audit: AuditClient,
                 erp: ErpInternalClient, today: date | None = None) -> None:
        self._lookup = lookup
        self._llm = llm
        self._audit = audit
        self._erp = erp
        self._today = today

    # ---------- 入口 ----------

    def start(self, command: ExtractCommand,
              on_stage: Callable[[str, str], None] | None = None) -> dict:
        run_id = str(uuid.uuid4())
        self._start_run(run_id, command)
        try:
            if on_stage:
                on_stage("extracting", "正在识别单据字段…")
            document = extract_text(command.file_name, command.content_type,
                                    command.content_b64)
            partial = extract_document_partial(document.text, self._llm)
            parse_ok = "parse_failed" not in partial.errors
            self._tool_call(run_id, command, 1, "extract_document",
                            {"file_name": command.file_name,
                             "mode": document.mode,
                             "errors": partial.errors},
                            parse_ok)
            session = ChatSession(
                session_id=str(uuid.uuid4()),
                idempotency_key=str(uuid.uuid4()),
                po_no=partial.po_no,
                receipt_date=partial.receipt_date,
                warehouse_code=partial.warehouse_code,
                lines=[{
                    "materialName": line.material_name,
                    "qty": float(line.qty) if line.qty is not None else None,
                    "materialCode": line.material_code,
                    "unitPrice": float(line.unit_price) if line.unit_price is not None else None,
                    "batchNo": line.batch_no,
                } for line in partial.lines],
                extract_mode=document.mode,
            )
            if on_stage:
                on_stage("validating", "正在匹配物料并校验草稿…")
            result = self._advance(session, command, run_id, partial.errors)
        except Exception:
            self._finish_run(run_id, "failed", command)
            raise
        self._finish_run(run_id, "success", command)
        return result

    def answer(self, session_data: dict | None, answers: dict | None,
               command: ExtractCommand,
               on_stage: Callable[[str, str], None] | None = None) -> dict:
        run_id = str(uuid.uuid4())
        self._start_run(run_id, command)
        try:
            session = ChatSession.from_dict(session_data)
            session = self._apply_answers(session, answers or {}, command)
            if on_stage:
                on_stage("validating", "正在应用补充信息并重新校验…")
            result = self._advance(session, command, run_id, [])
        except Exception:
            self._finish_run(run_id, "failed", command)
            raise
        self._finish_run(run_id, "success", command)
        return result

    # ---------- 状态推进 ----------

    def _advance(self, session: ChatSession, command: ExtractCommand,
                 run_id: str, notes: list[str]) -> dict:
        today = self._today or date.today()
        dept_ids = None if command.data_scope in ("1", "all") else (command.dept_ids or [])

        if session.action_id:
            try:
                stored = self._erp.get_action(session.action_id)
                draft = stored.get("draft") or stored
                return self._response(session, "created", draft,
                                      "草稿已生成，确认后才会写入业务数据。", run_id)
            except Exception:
                logger.warning("回读 action 失败，重新生成: %s", session.action_id,
                               exc_info=True)
                session.action_id = None

        questions: list[dict] = []
        draft = None
        notes = list(notes)

        if not session.po_no:
            questions.append(_question(
                "header.po_no", "text", "请提供采购单号（例如 PO-2026-0001）"))
            return self._response(
                session, "collect", None,
                self._prefix(notes) + "我还没识别到采购单号，请补充后继续。", run_id,
                questions)

        po = self._lookup.find_po(session.po_no, dept_ids)
        if po is None:
            questions.append(_question(
                "header.po_no", "text",
                "没有找到这张采购单，请确认单号（需已审批且在数据权限内）"))
            return self._response(
                session, "collect", None,
                self._prefix(notes) + "采购单不存在、未审批或不在数据权限内。", run_id,
                questions)

        if not session.lines:
            questions.append(_question(
                "lines.new", "textarea",
                "请补充行项目，每行「物料名称,数量」，例如：六角螺栓 M8,100"))
            return self._response(
                session, "collect", None,
                f"已识别采购单 {po.po_no}（{po.supplier_name}）。请补充行项目。",
                run_id, questions)

        for index, line in enumerate(session.lines, start=1):
            if not line.get("materialName"):
                questions.append(_question(
                    f"line.{index}.material", "text", f"第 {index} 行物料名称是什么？"))
            if line.get("qty") is None:
                questions.append(_question(
                    f"line.{index}.qty", "number", f"第 {index} 行数量是多少？"))

        if not session.receipt_date or normalize_date(session.receipt_date, today) is None:
            questions.append(_question(
                "header.receipt_date", "date", "收货日期是哪天？",
                placeholder=today.isoformat()))

        warehouses = self._lookup.warehouses()
        warehouse = next(
            (item for item in warehouses
             if item.code.lower() == (session.warehouse_code or "").lower()), None)
        if warehouse is None:
            questions.append(_question(
                "header.warehouse", "select", "货物入哪个仓库？",
                options=[{"value": item.code, "label": f"{item.code} · {item.name}"}
                         for item in warehouses]))

        if questions:
            return self._response(
                session, "collect", None,
                f"已识别采购单 {po.po_no}（{po.supplier_name}）。"
                f"还需要确认 {len(questions)} 项。",
                run_id, questions)

        extracted = ExtractedDoc(
            po_no=po.po_no,
            receipt_date=session.receipt_date,
            warehouse_code=session.warehouse_code,
            lines=[ExtractedLine(
                material_name=line["materialName"],
                qty=Decimal(str(line["qty"])),
                material_code=line.get("materialCode"),
                unit_price=(Decimal(str(line["unitPrice"]))
                            if line.get("unitPrice") is not None else None),
                batch_no=line.get("batchNo"),
            ) for line in session.lines],
        )
        draft = build_draft(
            extracted, po, warehouses, self._lookup,
            source={"fileName": command.file_name or "chat",
                    "extractMode": session.extract_mode},
            today=today,
        )

        questions = self._draft_questions(draft)
        if questions:
            return self._response(
                session, "collect", draft.as_dict(),
                f"草稿已生成，但还有 {len(questions)} 项需要确认。",
                run_id, questions)

        if draft.blockers > 0 or not draft.lines:
            blockers = [issue["message"] for issue in draft.header_issues]
            for line in draft.lines:
                blockers.extend(issue["message"] for issue in line.issues
                                if issue["severity"] == "block")
            detail = "；".join(blockers) or "草稿没有有效行项目"
            return self._response(
                session, "blocked", draft.as_dict(),
                f"以下问题无法通过对话自动解决：{detail}。请重新上传更清晰的文件，"
                "或改用表单录入。", run_id)

        if session.action_id is None:
            started = time.monotonic()
            try:
                action_id = self._erp.create_action(
                    run_id, {"draft": draft.as_dict(),
                             "idempotencyKey": session.idempotency_key})
            except Exception:
                self._tool_call(run_id, command, 2, "create_receipt_draft",
                                {"po_no": draft.po_no}, False, started)
                raise
            self._tool_call(run_id, command, 2, "create_receipt_draft",
                            {"po_no": draft.po_no, "line_count": len(draft.lines),
                             "blockers": draft.blockers}, True, started)
            session.action_id = action_id

        session.question_ids = []
        return self._response(
            session, "created", draft.as_dict(),
            f"草稿已生成，共 {len(draft.lines)} 行、{draft.warnings} 个提醒。"
            "确认后才会写入业务数据。", run_id)
    def _draft_questions(self, draft) -> list[dict]:
        questions: list[dict] = []
        seen: set[str] = set()

        def add(question: dict) -> None:
            if question["id"] not in seen:
                seen.add(question["id"])
                questions.append(question)

        for issue in draft.header_issues:
            if issue["code"] == "date_invalid":
                add(_question("header.receipt_date", "date", "收货日期无法识别，请重新选择"))
            elif issue["code"] == "warehouse_unknown":
                add(_question(
                    "header.warehouse", "select", "仓库编码不存在，请选择仓库",
                    options=[{"value": item.code, "label": f"{item.code} · {item.name}"}
                             for item in self._lookup.warehouses()]))
        for line in draft.lines:
            codes = {issue["code"] for issue in line.issues}
            index = line.line_no
            if line.candidates and ("match_ambiguous" in codes
                                    or "material_unmatched" in codes):
                add(_question(
                    f"line.{index}.candidate", "select",
                    f"第 {index} 行「{line.material_name}」匹配到多个候选，请选择",
                    options=[{
                        "value": item["materialCode"],
                        "label": (f'{item["materialCode"]} · {item["materialName"]}'
                                  f'（剩余 {item["remainingQty"]}）'),
                    } for item in line.candidates]))
            elif "material_unmatched" in codes:
                add(_question(
                    f"line.{index}.material", "text",
                    f"第 {index} 行未匹配到 PO 行项目，请提供正确的物料名称或编码"))
            if "qty_over" in codes or "qty_invalid" in codes:
                add(_question(
                    f"line.{index}.qty", "number", f"第 {index} 行数量需要调整",
                    max=float(line.remaining_qty) if line.remaining_qty is not None else None))
        return questions

    # ---------- 答案回填 ----------

    def _apply_answers(self, session: ChatSession, answers: dict,
                       command: ExtractCommand) -> ChatSession:
        if not isinstance(answers, dict) or len(answers) > MAX_ANSWERS:
            raise ChatSessionError("答案格式错误")
        allowed = set(session.question_ids)
        if not allowed:
            raise ChatSessionError("当前没有待回答的问题")
        dept_ids = None if command.data_scope in ("1", "all") else (command.dept_ids or [])
        today = self._today or date.today()

        for qid, raw in answers.items():
            qid = str(qid)
            if qid not in allowed:
                raise ChatSessionError(f"未知问题：{qid}")
            if qid == "header.po_no":
                po_no = _text(raw, 32)
                if not po_no:
                    raise ChatSessionError("采购单号不能为空")
                if po_no != session.po_no:
                    session.po_no = po_no
                    for line in session.lines:
                        line["materialCode"] = None
            elif qid == "header.receipt_date":
                normalized = normalize_date(str(raw or ""), today)
                if normalized is None:
                    raise ChatSessionError("日期格式应为 YYYY-MM-DD")
                session.receipt_date = normalized
            elif qid == "header.warehouse":
                code = _text(raw, 32)
                if not any(w.code.lower() == code.lower()
                           for w in self._lookup.warehouses()):
                    raise ChatSessionError(f"仓库不存在：{code}")
                session.warehouse_code = code
            elif qid == "lines.new":
                session.lines.extend(_parse_manual_lines(str(raw or "")))
            elif qid.startswith("line."):
                index = _line_index(qid, len(session.lines))
                line = session.lines[index]
                if qid.endswith(".material"):
                    line["materialName"] = _text(raw)
                    line["materialCode"] = None
                elif qid.endswith(".qty"):
                    qty = _decimal(raw)
                    if qty is None:
                        raise ChatSessionError("数量不能为空")
                    line["qty"] = float(qty)
                elif qid.endswith(".candidate"):
                    po = self._lookup.find_po(session.po_no, dept_ids)
                    if po is None:
                        raise ChatSessionError("采购单已失效，请重新开始")
                    code = _text(raw, 32)
                    matched = next(
                        (pl for pl in po.lines
                         if pl.material_code.lower() == code.lower()), None)
                    if matched is None:
                        raise ChatSessionError("候选物料不属于该采购单")
                    line["materialCode"] = matched.material_code
                    line["materialName"] = matched.material_name
                else:
                    raise ChatSessionError(f"未知问题：{qid}")
            else:
                raise ChatSessionError(f"未知问题：{qid}")

        session.answers.update({str(k): v for k, v in answers.items()})
        return session

    # ---------- 响应与审计 ----------

    def _response(self, session: ChatSession, stage: str, draft,
                  message: str, run_id: str, questions: list[dict] | None = None) -> dict:
        questions = questions or []
        session.question_ids = [item["id"] for item in questions]
        return {
            "stage": stage,
            "message": message,
            "session": session.to_dict(),
            "questions": questions,
            "draft": draft,
            "actionId": session.action_id,
            "runId": run_id,
        }

    @staticmethod
    def _prefix(notes: list[str]) -> str:
        if "parse_failed" in notes:
            return "未能自动识别文档结构，请手动补充信息。"
        return ""

    def _start_run(self, run_id: str, command: ExtractCommand) -> None:
        try:
            self._audit.start_run(run_id, command.user_id, mode=command.mode)
        except Exception:
            logger.warning("对话录入审计 start_run 失败", exc_info=True)

    def _finish_run(self, run_id: str, status: str,
                    command: ExtractCommand) -> None:
        try:
            self._audit.finish_run(run_id, status)
        except Exception:
            logger.warning("对话录入审计 finish_run 失败", exc_info=True)

    def _tool_call(self, run_id: str, command: ExtractCommand, seq: int,
                   tool: str, args: dict, ok: bool,
                   started: float | None = None) -> None:
        try:
            duration = int((time.monotonic() - started) * 1000) if started else 0
            self._audit.tool_call(run_id, command.user_id, seq, tool, args,
                                  duration, ok, mode=command.mode)
        except Exception:
            logger.warning("对话录入审计 tool_call 失败", exc_info=True)


def _line_index(qid: str, size: int) -> int:
    match = re.match(r"line\.(\d+)\.", qid)
    if not match:
        raise ChatSessionError(f"未知问题：{qid}")
    index = int(match.group(1)) - 1
    if index < 0 or index >= size:
        raise ChatSessionError("行号超出范围")
    return index


def _parse_manual_lines(text: str) -> list[dict]:
    lines: list[dict] = []
    for raw in (text or "").splitlines():
        raw = raw.strip()
        if not raw:
            continue
        parts = [part.strip() for part in re.split(r"[,，\t]", raw)]
        if not parts or not parts[0]:
            raise ChatSessionError("每行需要「物料名称,数量」")
        if len(parts) < 2:
            raise ChatSessionError(f"缺少数量：{raw}")
        qty = _decimal(parts[1])
        price = _decimal(parts[2]) if len(parts) > 2 and parts[2] else None
        lines.append({
            "materialName": _text(parts[0]),
            "qty": float(qty),
            "materialCode": None,
            "unitPrice": float(price) if price is not None else None,
            "batchNo": parts[3] if len(parts) > 3 and parts[3] else None,
        })
    if not lines:
        raise ChatSessionError("没有可用的行项目")
    if len(lines) > MAX_LINES:
        raise ChatSessionError("行项目过多")
    return lines
