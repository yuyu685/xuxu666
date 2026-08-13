"""监控变化行动建议 — 对检测到的竞品变化生成"影响判断 + 建议动作"。

把监控从"检测变化推消息"升级为"给决策建议"。用轻量 LLM 对每条变化
给出影响解读和可执行的建议动作，随飞书/钉钉通知一起推送。
生成失败时返回空串，不阻断通知。
"""

from __future__ import annotations

import json
import logging
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

logger = logging.getLogger(__name__)

_ADVICE_PROMPT = """你是竞品情报分析师，负责把竞品变化转化为决策建议。

基于以下检测到的竞品变化，输出简洁的行动建议。要求：
1. 逐条变化给出：**影响判断**（对我方产品/业务的影响）+ **建议动作**（1-2 条，具体可执行，不要空话）
2. 整体控制在 250 字以内，用 Markdown 列表
3. 只输出建议本身，不要复述"检测到变化"这类描述

变化列表（JSON）：
{changes_json}

分析重点：{focus}
"""


async def generate_change_advice(
    changes: list[dict[str, Any]],
    focus: str = "变化监控",
) -> str:
    """生成对变化的行动建议。

    Args:
        changes: 检测到的变化列表（{type, competitor, detail, severity}）。
        focus: 监控任务的分析重点。

    Returns:
        str: 行动建议文本；生成失败返回空串（不阻断通知）。
    """
    if not changes:
        return ""
    try:
        from app.services.llm_service import get_llm

        llm = get_llm(None)  # 主模型
        prompt = _ADVICE_PROMPT.format(
            changes_json=json.dumps(changes, ensure_ascii=False, indent=1),
            focus=focus,
        )
        response = await llm.ainvoke([SystemMessage(content=prompt)])
        return str(response.content).strip()
    except Exception as exc:
        logger.warning("Change advice generation failed: %s", exc)
        return ""
