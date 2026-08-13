"""采集数据质量评估单元测试。"""

from __future__ import annotations

from app.services.data_quality import (
    assess_competitor_data,
    assess_collection_quality,
    format_quality_note,
)


def _full_data():
    """数据完整（所有维度都有）的竞品数据。"""
    return {
        "competitor_name": "Notion",
        "url": "https://www.notion.so",
        "company_info": {"founded": "2013", "team_size": "500+"},
        "products": [
            {"name": "Notion", "key_features": ["Docs", "Wikis", "Projects"]}
        ],
        "pricing": [{"plan": "Plus", "price": "$10"}],
        "user_sentiment": {"avg_rating": 4.5, "review_count": 5000},
        "latest_news": [{"title": "Notion launches AI", "date": "2024-06"}],
    }


class TestAssessCompetitorData:
    def test_full_data_scores_100(self):
        result = assess_competitor_data(_full_data())
        assert result["score"] == 100
        assert result["missing"] == []

    def test_missing_pricing_and_sentiment(self):
        data = _full_data()
        del data["pricing"]
        del data["user_sentiment"]
        result = assess_competitor_data(data)
        assert "pricing" in result["missing"]
        assert "user_sentiment" in result["missing"]
        # 100 - 25(定价) - 20(口碑) = 55
        assert result["score"] == 55

    def test_products_without_features_counted_missing(self):
        """产品维度要求带 key_features（功能对比矩阵的基础）。"""
        data = _full_data()
        data["products"] = [{"name": "Notion", "description": "no features"}]
        result = assess_competitor_data(data)
        assert "products" in result["missing"]
        assert result["score"] == 70  # 100 - 30(功能)

    def test_empty_company_counts_missing(self):
        data = _full_data()
        data["company_info"] = {}
        result = assess_competitor_data(data)
        assert "company_info" in result["missing"]


class TestAssessCollectionQuality:
    def test_collection_quality_summary(self):
        collected = {"Notion": _full_data(), "Airtable": {"url": "https://airtable.com"}}
        result = assess_collection_quality(collected)
        assert result["overall"] == 50.0  # (100 + 0) / 2，空数据竞品 0 分
        assert "Airtable" in result["insufficient"]
        assert "Notion" not in result["insufficient"]

    def test_empty_collection(self):
        result = assess_collection_quality({})
        assert result["overall"] == 0
        assert result["competitors"] == {}


class TestFormatQualityNote:
    def test_note_mentions_insufficient_competitor(self):
        collected = {"Notion": _full_data(), "Airtable": {"url": "https://airtable.com"}}
        quality = assess_collection_quality(collected)
        note = format_quality_note(quality)
        assert "数据完整度" in note
        assert "Airtable" in note
        assert "数据不足" in note
