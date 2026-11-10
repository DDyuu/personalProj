from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel

from app.config import settings
from app.llm.client import build_llm
from app.pipeline import Principal, run_nl2sql
from app.semantic.catalog import load_catalog
from app.semantic.executor import execute

router = APIRouter()


class ChatRequest(BaseModel):
    question: str


class ChatResponse(BaseModel):
    question: str
    sql: str | None
    columns: list[str]
    rows: list[dict]
    tables: list[str]
    retries: int
    error: str | None
    notes: list[str]


_catalog_cache: dict[str, object] = {}


def _catalog():
    if "tables" not in _catalog_cache:
        tables, metrics = load_catalog(settings.meta_dsn)
        _catalog_cache["tables"] = tables
        _catalog_cache["metrics"] = metrics
    return _catalog_cache["tables"], _catalog_cache["metrics"]


def _metric_notes(question: str, metrics) -> list[str]:
    """问题里命中的指标，把口径说明一起返回。

    取数结果如果不带口径，不同人对同一个数字的理解会不一致，
    这比算错更麻烦。口径来自 meta.metric，不是模型编的。
    """
    return [m.definition_note for m in metrics
            if m.name_cn in question and m.definition_note]


@router.post("/chat", response_model=ChatResponse)
def chat(
    request: ChatRequest,
    x_user_id: int = Header(default=0),
    x_dept_ids: str = Header(default=""),
    x_data_scope: str = Header(default="dept"),
) -> ChatResponse:
    if x_user_id <= 0:
        raise HTTPException(status_code=401, detail="缺少 X-User-Id")

    dept_ids: list[int] | None
    if x_data_scope == "all":
        dept_ids = None
    else:
        dept_ids = [int(v) for v in x_dept_ids.split(",") if v.strip()]

    tables, metrics = _catalog()
    llm = build_llm(
        settings.llm_base_url, settings.llm_api_key,
        settings.llm_model, settings.llm_timeout_seconds,
    )

    outcome = run_nl2sql(
        question=request.question,
        principal=Principal(user_id=x_user_id, data_scope=x_data_scope, dept_ids=dept_ids),
        tables=tables,
        metrics=metrics,
        llm=llm,
        executor=lambda sql: _run(sql),
        max_retries=settings.max_sql_retries,
    )

    return ChatResponse(
        question=outcome.question,
        sql=outcome.sql,
        columns=outcome.columns,
        rows=outcome.rows,
        tables=outcome.tables,
        retries=outcome.retries,
        error=outcome.error,
        notes=_metric_notes(request.question, metrics),
    )


def _run(sql: str):
    result = execute(settings.ro_dsn, sql, settings.max_rows)
    return result.columns, result.rows
