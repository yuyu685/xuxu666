"""Pydantic Settings — 所有配置从 .env 文件及环境变量加载。

支持类型校验、默认值和注释，与 docker-compose + .env.example 对应。
"""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """CompetitorRadar 全局配置。

    所有字段自动从 .env / 环境变量加载，字段名与 .env.example 中的变量名一致。
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # -----------------------------------------------------------------------
    # 应用基础
    # -----------------------------------------------------------------------
    app_name: str = "CompetitorRadar"
    app_version: str = "0.1.0"
    app_env: str = "development"
    app_debug: bool = True
    app_secret_key: str = "change-me-to-a-random-secret-key-min-32-chars"
    app_log_level: str = "INFO"
    # CORS 允许的来源（逗号分隔）。默认 "*" 仅限本地开发；
    # 生产环境应配置为具体域名，如 "https://app.example.com"
    cors_origins: str = "*"

    # -----------------------------------------------------------------------
    # PostgreSQL（复用 Dify 实例）
    # -----------------------------------------------------------------------
    postgres_host: str = "db_postgres"
    postgres_port: int = 5432
    postgres_user: str = "postgres"
    postgres_password: str = "difyai123456"
    postgres_db: str = "competitor_radar"

    @property
    def database_url(self) -> str:
        """构造 SQLAlchemy 异步连接串 (asyncpg)。"""
        return (
            f"postgresql+asyncpg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @property
    def database_url_sync(self) -> str:
        """构造 SQLAlchemy 同步连接串 (psycopg2)，供 Alembic 使用。"""
        return (
            f"postgresql+psycopg2://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    # -----------------------------------------------------------------------
    # Redis（复用 Dify 实例）
    # -----------------------------------------------------------------------
    redis_host: str = "redis"
    redis_port: int = 6379
    redis_password: str = "difyai123456"
    redis_db: int = 3
    # 多副本部署时用 Redis 分布式锁保证调度器只在一个实例运行
    scheduler_lock_enabled: bool = True

    @property
    def celery_broker_url(self) -> str:
        return f"redis://:{self.redis_password}@{self.redis_host}:{self.redis_port}/4"

    @property
    def celery_result_backend(self) -> str:
        return f"redis://:{self.redis_password}@{self.redis_host}:{self.redis_port}/5"

    # -----------------------------------------------------------------------
    # Qdrant
    # -----------------------------------------------------------------------
    qdrant_host: str = "qdrant"
    qdrant_port: int = 6333
    qdrant_api_key: str = ""
    qdrant_collection_name: str = "competitor_radar_knowledge"
    qdrant_vector_size: int = 1024

    # -----------------------------------------------------------------------
    # LLM
    # -----------------------------------------------------------------------
    llm_primary_provider: str = "deepseek"
    llm_primary_model: str = "deepseek-v4-flash"
    llm_fallback_provider: str = "qwen"
    llm_fallback_model: str = "qwen3.8-max"

    openai_api_key: str = "sk-your-openai-api-key"
    openai_base_url: str = "https://api.openai.com/v1"

    deepseek_api_key: str = "sk-your-deepseek-api-key"
    deepseek_base_url: str = "https://api.deepseek.com/v1"

    qwen_api_key: str = "sk-your-qwen-api-key"
    qwen_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"

    embedding_provider: str = "qwen"
    embedding_model: str = "text-embedding-v3"

    # -----------------------------------------------------------------------
    # Firecrawl
    # -----------------------------------------------------------------------
    firecrawl_api_key: str = "fc-your-firecrawl-api-key"
    firecrawl_base_url: str = "https://api.firecrawl.dev"
    firecrawl_max_pages: int = 20
    firecrawl_max_depth: int = 3
    # 额度用尽或不想用时设为 false：采集工具返回明确提示，引导 LLM 用 Tavily 替代
    firecrawl_enabled: bool = True

    # -----------------------------------------------------------------------
    # Tavily
    # -----------------------------------------------------------------------
    tavily_api_key: str = "tvly-your-tavily-api-key"
    tavily_max_results: int = 10
    tavily_search_depth: str = "advanced"

    # -----------------------------------------------------------------------
    # Dify
    # -----------------------------------------------------------------------
    dify_api_url: str = "http://api:5001"
    dify_inner_api_key: str = ""

    # -----------------------------------------------------------------------
    # API 鉴权
    # -----------------------------------------------------------------------
    api_auth_key: str = ""  # 留空则不校验，生产环境必须设置

    # -----------------------------------------------------------------------
    # 通知 Webhook
    # -----------------------------------------------------------------------
    feishu_webhook_url: str = ""
    dingtalk_webhook_url: str = ""

    # -----------------------------------------------------------------------
    # 报告与图片存储（容器内为 /app/reports，reports_data 数据卷）
    # -----------------------------------------------------------------------
    reports_dir: str = "/app/reports"
    # R4.1 分析结果缓存：相同竞品集合在此时长内重复触发时复用已有报告（小时）
    analysis_cache_hours: int = 24

    # -----------------------------------------------------------------------
    # 服务端口
    # -----------------------------------------------------------------------
    fastapi_port: int = 8000
    fastapi_workers: int = 2


@lru_cache
def get_settings() -> Settings:
    """返回 Settings 单例（lru_cache 保证只实例化一次）。"""
    return Settings()


settings = get_settings()
