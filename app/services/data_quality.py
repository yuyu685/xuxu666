"""采集数据质量评估 — 计算每个竞品的数据完整度。

竞品情报的核心价值 = 数据准 × 快 × 稳。采集可能因数据源不稳定而缺字段
（Firecrawl 额度用尽、部分页面反爬等），本模块评估字段覆盖度，
让下游（分析/报告）明确知道哪些维度"数据不足"，避免硬凑出误导性结论。
"""

from __future__ import annotations

from typing import Any

# 维度权重（满分 100）：功能与定价是分析核心，权重最高
DIMENSION_WEIGHTS: dict[str, int] = {
    "products": 30,        # 产品功能（对比矩阵的基础）
    "pricing": 25,         # 定价
    "user_sentiment": 20,  # 口碑
    "company_info": 15,    # 公司信息
    "latest_news": 10,     # 新闻动态
}

# 各维度在采集数据中的字段名（可能不同来源命名略有差异）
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


def _products_have_features(data: dict[str, Any]) -> bool:
    """产品维度要求至少有一个产品带 key_features（功能对比的基础）。"""
    products = data.get("products")
    if not isinstance(products, list) or not products:
        return False
    for p in products:
        if isinstance(p, dict) and p.get("key_features"):
            return True
    return False


def assess_competitor_data(data: dict[str, Any]) -> dict[str, Any]:
    """评估单个竞品的采集数据完整度。

    Args:
        data: 该竞品的采集数据。

    Returns:
        {"score": 0-100, "missing": [缺失维度], "present": [有数据维度]}。
    """
    present: list[str] = []
    missing: list[str] = []

    for dim, weight in DIMENSION_WEIGHTS.items():
        keys = _FIELD_KEYS[dim]
        ok = _value_present(data, keys)
        # 产品维度额外要求带功能特征（否则分析做不出功能对比矩阵）
        if dim == "products" and ok:
            ok = _products_have_features(data)
        if ok:
            present.append(dim)
        else:
            missing.append(dim)

    score = sum(DIMENSION_WEIGHTS[d] for d in present)
    return {"score": score, "missing": missing, "present": present}


def assess_collection_quality(collected: dict[str, Any]) -> dict[str, Any]:
    """评估整次采集的数据质量。

    Args:
        collected: {竞品名: 采集数据}。

    Returns:
        {
          "competitors": {竞品名: {score, missing, present}},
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
            status = "完整"
        elif score >= 60:
            status = "基本完整"
        else:
            status = "数据不足"
        missing = "、".join(comp["missing"]) if comp["missing"] else "无"
        lines.append(f"- {name}：完整度 {score}%（{status}，缺失：{missing}）")
    return "⚠️ **数据完整度**（采集源受限时部分维度可能缺失）：\n" + "\n".join(lines)
