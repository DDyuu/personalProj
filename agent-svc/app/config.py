"""服务配置。全部来自环境变量，便于容器化与本地切换。"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="", env_file=".env", extra="ignore")

    db_host: str = "127.0.0.1"
    db_port: int = 5432
    db_name: str = "erp"
    agent_ro_user: str = "erp_agent_ro"
    agent_ro_password: str = "change_me_ro"

    meta_ro_user: str = "erp_meta_ro"
    meta_ro_password: str = "change_me_meta"

    erp_base_url: str = "http://127.0.0.1:8080"
    erp_internal_token: str = "local-dev-token"
    principal_cache_seconds: int = 60

    # KbClient 访问本进程 kb MCP 的 HTTP 入口（服务自身地址）
    svc_base_url: str = "http://127.0.0.1:8000"

    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = "gpt-4o-mini"
    llm_timeout_seconds: int = 60

    max_rows: int = 1000
    max_sql_retries: int = 2

    # RabbitMQ 消费
    mq_host: str = ""
    mq_port: int = 5672
    mq_user: str = "erp"
    mq_password: str = ""
    mq_exchange: str = "erp.events"
    mq_queue: str = "agent.attribution"
    consumer_enabled: bool = True

    # kb 工作记忆
    kb_rw_user: str = "erp_kb_rw"
    kb_rw_password: str = ""
    kb_embed_model_dir: str = ""
    kb_mcp_enabled: bool = True
    kb_backfill_enabled: bool = True

    # 归因子图
    attribution_max_steps: int = 6
    attribution_slow_days: int = 90
    attribution_price_warn_pct: float = 5.0
    attribution_price_block_pct: float = 10.0

    # 对话式采购助手
    assistant_max_steps: int = 6
    assistant_total_timeout: int = 45
    assistant_history_turns: int = 6
    assistant_history_max_chars: int = 4000

    # 供应商风险复核
    supplier_risk_days: int = 180
    supplier_risk_max_steps: int = 6
    supplier_on_time_warn: float = 0.8
    supplier_on_time_critical: float = 0.7
    supplier_overdue_warn_days: int = 5
    supplier_overdue_critical_days: int = 15
    supplier_price_warn_pct: float = 5.0
    supplier_price_critical_pct: float = 10.0

    @property
    def kb_rw_dsn(self) -> str:
        return (
            f"postgresql://{self.kb_rw_user}:{self.kb_rw_password}"
            f"@{self.db_host}:{self.db_port}/{self.db_name}"
        )

    @property
    def mq_dsn(self) -> str:
        return f"amqp://{self.mq_user}:{self.mq_password}@{self.mq_host}:{self.mq_port}/"

    @property
    def ro_dsn(self) -> str:
        return (
            f"postgresql://{self.agent_ro_user}:{self.agent_ro_password}"
            f"@{self.db_host}:{self.db_port}/{self.db_name}"
        )

    @property
    def meta_dsn(self) -> str:
        return (
            f"postgresql://{self.meta_ro_user}:{self.meta_ro_password}"
            f"@{self.db_host}:{self.db_port}/{self.db_name}"
        )


settings = Settings()
