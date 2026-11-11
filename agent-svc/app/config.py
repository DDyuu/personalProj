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

    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = "gpt-4o-mini"
    llm_timeout_seconds: int = 60

    max_rows: int = 1000
    max_sql_retries: int = 2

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
