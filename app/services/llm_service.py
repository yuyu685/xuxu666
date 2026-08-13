"""LLM 多模型切换服务。

支持 OpenAI / DeepSeek / Qwen 三种模型提供商，统一返回 LangChain BaseChatModel。
特性:
- 通过 config.model_name 动态选择 LLM
- 主模型失败时自动 fallback 到备用模型
- 统一接口: get_llm(model_name: str) -> BaseChatModel
"""

from __future__ import annotations

import logging
from functools import lru_cache
from typing import TYPE_CHECKING

from langchain_core.embeddings import Embeddings
from langchain_core.language_models import BaseChatModel

from app.config import settings

if TYPE_CHECKING:
    from langchain_openai import ChatOpenAI, OpenAIEmbeddings

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 模型名称 → (provider, actual_model_id) 映射
# ---------------------------------------------------------------------------

_MODEL_REGISTRY: dict[str, tuple[str, str]] = {
    "gpt-4o": ("openai", "gpt-4o"),
    "gpt-4o-mini": ("openai", "gpt-4o-mini"),
    "deepseek-chat": ("deepseek", "deepseek-chat"),
    "deepseek-v4-flash": ("deepseek", "deepseek-v4-flash"),
    "qwen-max": ("qwen", "qwen-max"),
    "qwen-plus": ("qwen", "qwen-plus"),
    "qwen3.8-max": ("qwen", "qwen3.8-max"),
}


# ---------------------------------------------------------------------------
# 公开 API
# ---------------------------------------------------------------------------


def get_llm(
    model_name: str | None = None,
    temperature: float = 0.3,
    streaming: bool = False,
) -> BaseChatModel:
    """获取 LLM 实例（支持多模型切换和自动 fallback）。

    Args:
        model_name: 模型名称，如 'gpt-4o'、'deepseek-chat'、'qwen-max'。
                    None 时使用 settings.llm_primary_model。
        temperature: 生成温度 (0.0~2.0)，分析任务推荐 0.1~0.3。
        streaming: 是否启用流式输出。分析任务默认关闭（避免长连接中断）。

    Returns:
        BaseChatModel: LangChain 兼容的 Chat Model 实例。

    Raises:
        ValueError: 如果模型名称不在注册表中且无法识别 provider。

    Examples:
        >>> llm = get_llm("gpt-4o")
        >>> response = await llm.ainvoke("你好")
    """
    name = model_name or settings.llm_primary_model
    logger.info("Creating LLM: model=%s, temperature=%.2f", name, temperature)

    try:
        return _create_llm(name, temperature, streaming)
    except Exception as exc:
        logger.warning("Primary model %s failed: %s. Trying fallback.", name, exc)
        fallback_name = settings.llm_fallback_model
        if fallback_name != name:
            try:
                return _create_llm(fallback_name, temperature, streaming)
            except Exception as fallback_exc:
                logger.error("Fallback model %s also failed: %s", fallback_name, fallback_exc)
                # 最后的兜底 — 尝试 deepseek-chat
                return _create_llm("deepseek-chat", temperature, streaming)
        raise


def get_embedding_model() -> Embeddings:
    """获取 Embedding 模型实例。

    Returns:
        Embeddings: LangChain 兼容的 Embedding 模型。

    Examples:
        >>> embeddings = get_embedding_model()
        >>> vectors = await embeddings.aembed_documents(["文本1", "文本2"])
    """
    provider = settings.embedding_provider
    model = settings.embedding_model
    logger.info("Creating embedding model: %s/%s", provider, model)
    return _create_embedding(provider, model)


# ---------------------------------------------------------------------------
# 内部实现
# ---------------------------------------------------------------------------


def _create_llm(
    model_name: str,
    temperature: float,
    streaming: bool,
) -> BaseChatModel:
    """根据 model_name 创建对应的 LLM 实例。"""
    from langchain_openai import ChatOpenAI

    mapping = _MODEL_REGISTRY.get(model_name)
    if mapping is None:
        raise ValueError(
            f"不支持的模型: {model_name}。"
            f"支持: {list(_MODEL_REGISTRY.keys())}"
        )

    provider, actual_model = mapping

    if provider == "openai":
        return ChatOpenAI(
            model=actual_model,
            temperature=temperature,
            streaming=streaming,
            api_key=settings.openai_api_key,
            base_url=settings.openai_base_url,
            max_retries=3,
            timeout=300,
            request_timeout=300,
        )

    if provider == "deepseek":
        return ChatOpenAI(
            model=actual_model,
            temperature=temperature,
            streaming=streaming,
            api_key=settings.deepseek_api_key,
            base_url=settings.deepseek_base_url,
            max_retries=3,
            timeout=300,
            request_timeout=300,
        )

    if provider == "qwen":
        return ChatOpenAI(
            model=actual_model,
            temperature=temperature,
            streaming=streaming,
            api_key=settings.qwen_api_key,
            base_url=settings.qwen_base_url,
            max_retries=3,
            timeout=300,
            request_timeout=300,
        )

    raise ValueError(f"未知的 provider: {provider}")


def _create_embedding(provider: str, model: str) -> Embeddings:
    """创建 Embedding 模型。"""
    from langchain_openai import OpenAIEmbeddings

    if provider == "openai":
        return OpenAIEmbeddings(
            model=model,
            api_key=settings.openai_api_key,
            base_url=settings.openai_base_url,
        )

    if provider == "deepseek":
        return OpenAIEmbeddings(
            model="text-embedding-3-small",
            api_key=settings.deepseek_api_key,
            base_url=settings.deepseek_base_url,
        )

    if provider == "qwen":
        return QwenEmbeddings(
            model=model,
            api_key=settings.qwen_api_key,
        )

    raise ValueError(f"不支持的 Embedding provider: {provider}")


# ---------------------------------------------------------------------------
# 自定义 Qwen Embedding（DashScope API 格式不兼容 OpenAI）
# ---------------------------------------------------------------------------

import asyncio
from typing import Coroutine


class QwenEmbeddings(Embeddings):
    """阿里云 DashScope 文本嵌入模型。

    DashScope embedding API 使用 {input: {texts: [...]}} 格式，
    与 OpenAI 的 {input: [...]} 格式不兼容，需要独立实现。
    """

    def __init__(self, model: str, api_key: str) -> None:
        self.model = model
        self.api_key = api_key
        self._api_url = "https://dashscope.aliyuncs.com/api/v1/services/embeddings/text-embedding/text-embedding"

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """同步嵌入文档列表（通过 asyncio 桥接）。"""
        return asyncio.run(self.aembed_documents(texts))

    def embed_query(self, text: str) -> list[float]:
        """同步嵌入查询文本。"""
        return asyncio.run(self.aembed_query(text))

    async def aembed_documents(self, texts: list[str]) -> list[list[float]]:
        """异步批量嵌入文档。"""
        import httpx

        if not texts:
            return []

        # DashScope 单次最多 25 条，分批处理
        batch_size = 25
        all_embeddings: list[list[float]] = []

        async with httpx.AsyncClient(timeout=60.0) as client:
            for i in range(0, len(texts), batch_size):
                batch = texts[i : i + batch_size]
                payload = {
                    "model": self.model,
                    "input": {"texts": batch},
                }
                headers = {
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                }
                resp = await client.post(self._api_url, json=payload, headers=headers)
                resp.raise_for_status()
                data = resp.json()
                embeddings_batch = [
                    item["embedding"]
                    for item in data.get("output", {}).get("embeddings", [])
                ]
                all_embeddings.extend(embeddings_batch)

        return all_embeddings

    async def aembed_query(self, text: str) -> list[float]:
        """异步嵌入单个查询文本。"""
        results = await self.aembed_documents([text])
        return results[0] if results else []
