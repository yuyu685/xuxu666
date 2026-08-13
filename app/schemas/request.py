"""请求 Schema — FastAPI 接口入参校验。"""

from __future__ import annotations

from pydantic import BaseModel, Field, HttpUrl


class CompetitorInput(BaseModel):
    """单个竞品输入。

    Examples:
        >>> CompetitorInput(name="Notion", url="https://www.notion.so")
    """

    name: str = Field(
        ...,
        min_length=1,
        max_length=256,
        description="竞品名称",
        examples=["Notion"],
    )
    url: str = Field(
        default="",
        min_length=0,
        max_length=2048,
        description="竞品官网 URL（可留空，系统自动搜索）",
        examples=["https://www.notion.so"],
    )


class AnalyzeRequest(BaseModel):
    """触发竞品分析请求。

    Examples:
        >>> AnalyzeRequest(
        ...     competitors=[{"name": "Notion", "url": "https://www.notion.so"}],
        ...     focus="产品功能与定价对比",
        ...     model="gpt-4o",
        ... )
    """

    competitors: list[CompetitorInput] = Field(
        ...,
        min_length=1,
        max_length=5,
        description="要分析的竞品列表，最多 5 个（并发采集）",
    )
    focus: str = Field(
        default="全方位分析",
        min_length=1,
        max_length=512,
        description="分析侧重点，如'定价策略'、'功能对比'",
    )
    model: str = Field(
        default="deepseek-v4-flash",
        pattern=r"^(gpt-4o|gpt-4o-mini|deepseek-chat|deepseek-v4-flash|qwen-max|qwen-plus|qwen3\.8-max)$",
        description="使用的 LLM 模型: deepseek-v4-flash / gpt-4o / qwen3.8-max 等",
    )


class MonitorRequest(BaseModel):
    """创建定时监控任务。

    Examples:
        >>> MonitorRequest(
        ...     competitors=[{"name": "Notion", "url": "https://www.notion.so"}],
        ...     schedule_cron="0 9 * * 1",
        ...     notify_channels=["feishu"],
        ... )
    """

    competitors: list[CompetitorInput] = Field(
        ...,
        min_length=1,
        max_length=5,
        description="要监控的竞品列表",
    )
    schedule_cron: str = Field(
        ...,
        min_length=1,
        max_length=64,
        description="Cron 表达式，如 '0 9 * * 1' 表示每周一早 9 点",
        examples=["0 9 * * 1"],
    )
    notify_channels: list[str] = Field(
        default_factory=list,
        description="通知渠道: feishu / dingtalk / email",
        examples=[["feishu", "dingtalk"]],
    )
    priority: str = Field(
        default="normal",
        pattern=r"^(high|normal)$",
        description="竞品重要度: high（高价值，建议高频率监控）/ normal",
        examples=["normal"],
    )
