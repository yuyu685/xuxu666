"""Prompts 包 — Agent 系统提示词模板。

每个模块导出一个或多个 ChatPromptTemplate，按职责分离：
- collector_prompt: 数据采集指令
- analyzer_prompt: 多维度深度分析指令
- report_prompt: 报告生成指令
"""

from app.prompts.collector_prompt import (
    COLLECTOR_SYSTEM_PROMPT,
    COLLECTOR_TASK_TEMPLATE,
)
from app.prompts.analyzer_prompt import (
    ANALYZER_SYSTEM_PROMPT,
    ANALYZER_TASK_TEMPLATE,
)
from app.prompts.report_prompt import (
    REPORT_SYSTEM_PROMPT,
    REPORT_TASK_TEMPLATE,
)

__all__ = [
    "COLLECTOR_SYSTEM_PROMPT",
    "COLLECTOR_TASK_TEMPLATE",
    "ANALYZER_SYSTEM_PROMPT",
    "ANALYZER_TASK_TEMPLATE",
    "REPORT_SYSTEM_PROMPT",
    "REPORT_TASK_TEMPLATE",
]
