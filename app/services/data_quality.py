"""采集数据质量评估 — 计算每个竞品的数据完整度与丰富度。

竞品情报的核心价值 = 数据准 × 快 × 稳。采集可能因数据源不稳定而缺字段
（Firecrawl 额度用尽、部分页面反爬等）。本模块评估字段覆盖度与数据丰富度：

- **存在性**：维度有没有数据
- **丰富度**：数据是否够深（如定价只有套餐名没价格 = 浅数据，只给部分分）

让下游（分析/报告）明确知道哪些维度"数据不足"或"数据偏浅"，避免硬凑误导。
"""

from __future__ import annotations

from typing import Any

# 维度满分权重（合计 100）
_DIMENSION_FULL: dict[str, int] = {
    "products": 30,         # 产品功能（对比矩阵的基础）
    "pricing": 25,          # 定价
    "user_sentiment": 20,   # 口碑
    "company_info": 15,     # 公司信息
    "latest_news": 10,      # 新闻动态
}

# 各维度的部分分（数据浅但非空）
_DIMENSION_PARTIAL: dict[str, int] = {
    "products": 15,
    "pricing": 12,
    "user_sentiment": 10,
    "company_info": 8,
    "latest_news": 5,
}

_FIELD_KEYS: dict[str, list[str]] = {
    "products": ["products"],
    "pricing": ["pricing"],
    "user_sentiment": ["user_sentiment", "sentiment"],
    "company_info": ["company_info", "company"],
    "latest_news": ["latest_news", "news"],
}


def _value_present(data: dict[str, Any], keys: list[str]) -> bool:
    """判断某维度数据是否有效存在。"""
    for key in keys:
        val = data.get(key)
        if val is None:
            continue
        if isinstance(val, list) and len(val) > 0:
            return True
        if isinstance(val, dict) and len(val) > 0:
            return True
        if isinstance(val, str) and val.strip():
            return True
        if isinstance(val, (int, float, bool)):
            return True
    return False


def _get_dim_value(data: dict[str, Any], keys: list[str]) -> Any:
    for key in keys:
        if data.get(key) is not None:
            return data[key]
    return None


def _pricing_richness(pricing: Any) -> tuple[int, str]:
    """定价维度：≥2 个带价格的套餐 = 满；仅 1 个带价格 = 部分（样本少）；只有套餐无价格 = 部分。"""
    if not isinstance(pricing, list) or not pricing:
        return 0, "无定价数据"
    plans_with_price = [p for p in pricing if isinstance(p, dict) and p.get("price")]
    if len(plans_with_price) >= 2:
        return _DIMENSION_FULL["pricing"], ""
    if len(plans_with_price) == 1:
        return _DIMENSION_PARTIAL["pricing"], "定价样本少（仅 1 个价格点）"
    return _DIMENSION_PARTIAL["pricing"], "有套餐但缺价格"


# 口碑样本量阈值：评论数 ≥20 或评论文本条目 ≥3 才视为足够样本（避免小样本被当满分）
_MIN_REVIEW_COUNT = 20
_MIN_SAMPLE_TEXTS = 3


def _sentiment_richness(sentiment: Any) -> tuple[int, str]:
    """口碑维度：有评分/评论数且有文本，且样本量足够 = 满；样本少或缺文本 = 部分。"""
    if not isinstance(sentiment, dict) or not sentiment:
        return 0, "无口碑数据"
    has_number = sentiment.get("avg_rating") is not None or sentiment.get("review_count")
    text_fields = ("top_praise", "top_complaints", "sample_reviews", "reviews", "key_pain_points")
    text_items = [sentiment.get(k) for k in text_fields]
    has_text = any(text_items)
    # 样本量评估：review_count 足够，或文本条目总数达到阈值
    review_count = sentiment.get("review_count") or 0
    text_total = 0
    for t in text_items:
        if isinstance(t, list):
            text_total += len(t)
        elif isinstance(t, str) and t.strip():
            text_total += 1
    enough_sample = (
        (isinstance(review_count, (int, float)) and review_count >= _MIN_REVIEW_COUNT)
        or text_total >= _MIN_SAMPLE_TEXTS
    )
    if has_number and has_text and enough_sample:
        return _DIMENSION_FULL["user_sentiment"], ""
    if has_number or has_text:
        return _DIMENSION_PARTIAL["user_sentiment"], "口碑数据较浅（样本少或缺评分/评论）"
    return _DIMENSION_PARTIAL["user_sentiment"], "口碑数据较浅"


def _company_richness(company: Any) -> tuple[int, str]:
    """公司信息：≥2 个字段 = 满；只有 1 个 = 部分。"""
    if not isinstance(company, dict) or not company:
        return 0, "无公司信息"
    filled = sum(1 for v in company.values() if v)
    if filled >= 2:
        return _DIMENSION_FULL["company_info"], ""
    return _DIMENSION_PARTIAL["company_info"], "公司信息较浅"


def _news_richness(news: Any) -> tuple[int, str]:
    """新闻维度：≥2 条带摘要/日期 = 满；仅 1 条 = 部分（信息少）；只有标题 = 部分。"""
    if not isinstance(news, list) or not news:
        return 0, "无新闻数据"
    rich = [
        n for n in news
        if isinstance(n, dict) and (n.get("summary") or n.get("date") or n.get("content"))
    ]
    if len(rich) >= 2:
        return _DIMENSION_FULL["latest_news"], ""
    if len(rich) == 1:
        return _DIMENSION_PARTIAL["latest_news"], "新闻信息较浅（仅 1 条）"
    return _DIMENSION_PARTIAL["latest_news"], "新闻仅标题"


def _products_richness(products: Any) -> tuple[int, str]:
    """产品维度：≥1 产品带 ≥2 个功能 = 满；仅 1 个功能 = 部分；0 个功能 = 缺失。"""
    if not isinstance(products, list) or not products:
        return 0, "无产品数据"
    best = 0  # 0=缺失, 1=部分
    for p in products:
        if isinstance(p, dict):
            features = p.get("key_features") or p.get("features") or []
            if isinstance(features, list) and len(features) >= 2:
                return _DIMENSION_FULL["products"], ""
            if isinstance(features, list) and len(features) == 1:
                best = max(best, 1)
    if best == 1:
        return _DIMENSION_PARTIAL["products"], "功能信息较浅（仅 1 个功能）"
    return 0, "无产品功能数据"


def assess_competitor_data(data: dict[str, Any]) -> dict[str, Any]:
    """评估单个竞品的采集数据完整度与丰富度。

    Args:
        data: 该竞品的采集数据。

    Returns:
        {"score": 0-100, "missing": [缺失维度], "partial": {维度: 说明}, "present": [有数据维度]}。
    """
    present: list[str] = []
    missing: list[str] = []
    partial: dict[str, str] = {}

    score = 0
    # 各维度：0 = 缺失，部分分 = 浅数据，满分 = 丰富
    richness_checks = {
        "products": lambda d: _products_richness(_get_dim_value(d, _FIELD_KEYS["products"])),
        "pricing": lambda d: _pricing_richness(_get_dim_value(d, _FIELD_KEYS["pricing"])),
        "user_sentiment": lambda d: _sentiment_richness(_get_dim_value(d, _FIELD_KEYS["user_sentiment"])),
        "company_info": lambda d: _company_richness(_get_dim_value(d, _FIELD_KEYS["company_info"])),
        "latest_news": lambda d: _news_richness(_get_dim_value(d, _FIELD_KEYS["latest_news"])),
    }

    for dim, check in richness_checks.items():
        points, note = check(data)
        if points == 0:
            missing.append(dim)
        else:
            present.append(dim)
            score += points
            if points < _DIMENSION_FULL[dim]:
                partial[dim] = note

    return {"score": score, "missing": missing, "partial": partial, "present": present}


def assess_collection_quality(collected: dict[str, Any]) -> dict[str, Any]:
    """评估整次采集的数据质量。

    Args:
        collected: {竞品名: 采集数据}。

    Returns:
        {
          "competitors": {竞品名: {score, missing, partial, present}},
          "overall": 平均分,
          "insufficient": [低分竞品列表],
        }
    """
    per_competitor: dict[str, dict[str, Any]] = {}
    for name, data in collected.items():
        if isinstance(data, dict):
            per_competitor[name] = assess_competitor_data(data)

    if not per_competitor:
        return {"competitors": {}, "overall": 0, "insufficient": []}

    overall = round(sum(c["score"] for c in per_competitor.values()) / len(per_competitor), 1)
    insufficient = [name for name, c in per_competitor.items() if c["score"] < 60]

    return {
        "competitors": per_competitor,
        "overall": overall,
        "insufficient": insufficient,
    }


def format_quality_note(quality: dict[str, Any]) -> str:
    """把质量评估格式化为报告里的提示文本（空质量则返回空串）。"""
    if not quality.get("competitors"):
        return ""
    lines = []
    for name, comp in quality["competitors"].items():
        score = comp["score"]
        if score >= 80:
            # 高分但有缺失维度时不标"完整"，避免与报告正文的"数据不足"表述矛盾
            status = "基本完整" if comp["missing"] else "完整"
        elif score >= 60:
            status = "基本完整"
        else:
            status = "数据不足"
        parts = []
        if comp["missing"]:
            parts.append(f"缺失：{'、'.join(comp['missing'])}")
        if comp["partial"]:
            parts.append(f"偏浅：{'；'.join(comp['partial'].values())}")
        detail = f"（{'，'.join(parts)}）" if parts else ""
        lines.append(f"- {name}：完整度 {score}%（{status}{detail}）")
    return "⚠️ **数据完整度**（采集源受限时部分维度可能缺失）：\n" + "\n".join(lines)
