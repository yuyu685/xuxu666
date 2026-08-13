"""Qdrant 向量存储服务 — 封装 Qdrant 客户端操作。

提供:
- Collection 管理（自动创建）
- 文档向量化 + Upsert
- 语义搜索（支持 payload 过滤）
- 批量删除
"""

from __future__ import annotations

import logging
from typing import Any

from langchain_core.embeddings import Embeddings
from qdrant_client import AsyncQdrantClient, models
from qdrant_client.http.exceptions import UnexpectedResponse

from app.config import settings

logger = logging.getLogger(__name__)

# 距离度量: Cosine 适合语义搜索
_DISTANCE = models.Distance.COSINE


class VectorStoreService:
    """Qdrant 向量存储服务。

    封装 Qdrant 异步客户端的常用操作：collection 创建、upsert、search、delete。

    Usage:
        service = VectorStoreService()
        await service.ensure_collection()
        await service.upsert(doc_id="...", content="...", metadata={...})
        results = await service.search(query="...", top_k=5)
    """

    def __init__(self) -> None:
        """初始化 Qdrant 客户端。

        Args:
            host: Qdrant 服务地址。
            port: Qdrant HTTP 端口。
            api_key: API Key（本地部署通常为空）。
            collection_name: 默认 collection 名称。
            vector_size: 向量维度。
        """
        self.host = settings.qdrant_host
        self.port = settings.qdrant_port
        self.api_key = settings.qdrant_api_key or None
        self.collection_name = settings.qdrant_collection_name
        self.vector_size = settings.qdrant_vector_size

        self._client: AsyncQdrantClient | None = None
        self._embeddings: Embeddings | None = None

    @property
    def client(self) -> AsyncQdrantClient:
        """延迟初始化 Qdrant 客户端。"""
        if self._client is None:
            self._client = AsyncQdrantClient(
                host=self.host,
                port=self.port,
                api_key=self.api_key,
                timeout=30.0,
            )
        return self._client

    @property
    def embeddings(self) -> Embeddings:
        """延迟初始化 Embedding 模型。"""
        if self._embeddings is None:
            from app.services.llm_service import get_embedding_model
            self._embeddings = get_embedding_model()
        return self._embeddings

    # -----------------------------------------------------------------------
    # Collection 管理
    # -----------------------------------------------------------------------

    async def ensure_collection(self) -> None:
        """确保目标 collection 存在，不存在则自动创建。

        幂等操作 — 多次调用不会重复创建。
        """
        try:
            collections = await self.client.get_collections()
            names = [c.name for c in collections.collections]
            if self.collection_name in names:
                logger.debug("Collection %r already exists", self.collection_name)
                return

            await self.client.create_collection(
                collection_name=self.collection_name,
                vectors_config=models.VectorParams(
                    size=self.vector_size,
                    distance=_DISTANCE,
                ),
            )
            logger.info("Collection %r created (dim=%d)", self.collection_name, self.vector_size)

        except Exception as exc:
            logger.error("Failed to ensure collection: %s", exc)
            raise

    async def delete_collection(self) -> bool:
        """删除 collection（谨慎操作）。

        Returns:
            bool: 是否成功删除。
        """
        try:
            await self.client.delete_collection(self.collection_name)
            logger.warning("Collection %r deleted", self.collection_name)
            return True
        except UnexpectedResponse:
            logger.info("Collection %r not found, nothing to delete", self.collection_name)
            return False

    # -----------------------------------------------------------------------
    # 写入操作
    # -----------------------------------------------------------------------

    async def upsert(
        self,
        doc_id: str,
        content: str,
        metadata: dict[str, Any] | None = None,
    ) -> str | None:
        """将文档向量化后写入 Qdrant（upsert 语义，存在则更新）。

        Args:
            doc_id: 文档唯一 ID（建议使用 UUID）。
            content: 文档文本内容。
            metadata: 附加元数据（存入 payload）。

        Returns:
            str | None: 成功返回 Qdrant point ID，失败返回 None。
        """
        try:
            # 向量化
            vector = await self.embeddings.aembed_query(content)

            # Upsert
            await self.client.upsert(
                collection_name=self.collection_name,
                points=[
                    models.PointStruct(
                        id=doc_id,
                        vector=vector,
                        payload={
                            **(metadata or {}),
                            "content": content[:8000],  # 限制 payload 大小
                            "doc_id": doc_id,
                        },
                    ),
                ],
            )
            logger.debug("Upserted doc %s", doc_id)
            return doc_id

        except Exception as exc:
            logger.error("Upsert failed for doc %s: %s", doc_id, exc)
            return None

    async def upsert_batch(
        self,
        documents: list[dict[str, Any]],
    ) -> int:
        """批量写入文档。

        Args:
            documents: [
                {"doc_id": "...", "content": "...", "metadata": {...}},
                ...
            ]

        Returns:
            int: 成功写入的文档数。
        """
        if not documents:
            return 0

        try:
            texts = [d["content"] for d in documents]
            vectors = await self.embeddings.aembed_documents(texts)

            points = [
                models.PointStruct(
                    id=d["doc_id"],
                    vector=vec,
                    payload={
                        **(d.get("metadata", {})),
                        "content": d["content"][:8000],
                        "doc_id": d["doc_id"],
                    },
                )
                for d, vec in zip(documents, vectors)
            ]

            await self.client.upsert(
                collection_name=self.collection_name,
                points=points,
            )
            logger.info("Batch upserted %d documents", len(points))
            return len(points)

        except Exception as exc:
            logger.error("Batch upsert failed: %s", exc)
            return 0

    # -----------------------------------------------------------------------
    # 搜索操作
    # -----------------------------------------------------------------------

    async def search(
        self,
        query: str,
        top_k: int = 5,
        filters: dict[str, Any] | None = None,
        score_threshold: float = 0.0,
    ) -> list[dict[str, Any]]:
        """语义搜索 — 返回最相关的文档及其 payload。

        Args:
            query: 搜索查询文本。
            top_k: 返回 top_k 条最相关记录。
            filters: 可选的 payload 过滤条件。
                    如: {"source": "industry_report"} 只检索行业报告。
            score_threshold: 最低相似度阈值（0.0~1.0），低于此分数的结果不返回。

        Returns:
            list[dict]: [{"id": "...", "score": 0.95, "payload": {...}}, ...]
        """
        try:
            query_vector = await self.embeddings.aembed_query(query)

            qdrant_filter = None
            if filters:
                conditions = [
                    models.FieldCondition(
                        key=k,
                        match=models.MatchValue(value=v),
                    )
                    for k, v in filters.items()
                ]
                qdrant_filter = models.Filter(must=conditions)

            # Qdrant v1.12+ 使用 query_points 替代 search
            results = await self.client.query_points(
                collection_name=self.collection_name,
                query=models.NearestQuery(nearest=query_vector),
                limit=top_k,
                query_filter=qdrant_filter,
                score_threshold=score_threshold,
                with_payload=True,
            )

            return [
                {
                    "id": r.id,
                    "score": r.score,
                    "payload": r.payload or {},
                }
                for r in results.points
            ]

        except Exception as exc:
            logger.error("Search failed for '%s': %s", query, exc)
            return []

    # -----------------------------------------------------------------------
    # 删除操作
    # -----------------------------------------------------------------------

    async def delete(self, doc_ids: list[str]) -> bool:
        """按 ID 列表删除文档。

        Args:
            doc_ids: 要删除的文档 ID 列表。

        Returns:
            bool: 删除成功返回 True。
        """
        try:
            await self.client.delete(
                collection_name=self.collection_name,
                points_selector=models.PointIdsList(points=doc_ids),
            )
            logger.info("Deleted %d documents", len(doc_ids))
            return True
        except Exception as exc:
            logger.error("Delete failed: %s", exc)
            return False

    async def delete_by_filter(self, filters: dict[str, Any]) -> int:
        """按条件批量删除文档。

        Args:
            filters: payload 过滤条件（与 search 相同语法）。

        Returns:
            int: 删除的文档数（估计值）。
        """
        try:
            conditions = [
                models.FieldCondition(
                    key=k,
                    match=models.MatchValue(value=v),
                )
                for k, v in filters.items()
            ]

            result = await self.client.delete(
                collection_name=self.collection_name,
                points_selector=models.FilterSelector(
                    filter=models.Filter(must=conditions),
                ),
            )
            logger.info("Deleted by filter: %s", filters)
            return 0  # Qdrant 不返回精确删除数量
        except Exception as exc:
            logger.error("Delete by filter failed: %s", exc)
            return 0

    # -----------------------------------------------------------------------
    # 工具方法
    # -----------------------------------------------------------------------

    async def collection_info(self) -> dict[str, Any]:
        """获取 collection 的统计信息。

        Returns:
            dict: {"name": "...", "points_count": N, "vector_size": N}
        """
        try:
            info = await self.client.get_collection(self.collection_name)
            return {
                "name": self.collection_name,
                "points_count": info.points_count,
                "vector_size": info.config.params.vectors.size,
            }
        except Exception as exc:
            logger.error("Failed to get collection info: %s", exc)
            return {"name": self.collection_name, "error": str(exc)}

    async def close(self) -> None:
        """关闭客户端连接。"""
        if self._client is not None:
            await self._client.close()
            self._client = None
            logger.debug("Qdrant client closed")
