"""采集数据质量评估单元测试。"""

from __future__ import annotations

from app.services.data_quality import (
    assess_competitor_data,
    assess_collection_quality,
    format_quality_note,
)


def _full_data():
    """数据完整且丰富（所有维度都有足够内容）的竞品数据。"""
    return {
        "competitor_name": "Notion",
        "url": "https://www.notion.so",
        "company_info": {"founded": "2013", "team_size": "500+"},
        "products": [
            {"name": "Notion", "key_features": ["Docs", "Wikis", "Projects"]}
        ],
        "pricing": [
            {"plan": "Plus", "price": "$10"},
            {"plan": "Business", "price": "$20"},
        ],
        "user_sentiment": {
            "avg_rating": 4.5,
            "review_count": 5000,
            "top_praise": ["Flexible", "Beautiful UI"],
        },
        "latest_news": [
            {"title": "Notion launches AI", "date": "2024-06"},
            {"title": "Notion raises Series C", "date": "2024-07"},
        ],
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


class TestRichnessScoring:
    """浅数据只给部分分。"""

    def test_pricing_without_price_is_partial(self):
        """有套餐名但没价格 → 定价只给部分分。"""
        data = _full_data()
        data["pricing"] = [{"plan": "Plus"}]
        result = assess_competitor_data(data)
        assert "pricing" in result["partial"]
        # 100 - 25(定价满分) + 12(定价部分) = 87
        assert result["score"] == 87

    def test_sentiment_without_text_is_partial(self):
        """有评分但无评论文本 → 口碑只给部分分。"""
        data = _full_data()
        data["user_sentiment"] = {"avg_rating": 4.5}
        result = assess_competitor_data(data)
        assert "user_sentiment" in result["partial"]
        # 100 - 20 + 10 = 90
        assert result["score"] == 90

    def test_full_data_scores_100_with_richness(self):
        """数据完整且丰富（含评论文本）才得满分。"""
        result = assess_competitor_data(_full_data())
        assert result["score"] == 100
        assert result["partial"] == {}

    def test_news_without_summary_is_partial(self):
        """新闻只有标题无摘要/日期 → 只给部分分。"""
        data = _full_data()
        data["latest_news"] = [{"title": "Some announcement"}]
        result = assess_competitor_data(data)
        assert "latest_news" in result["partial"]
        # 100 - 10 + 5 = 95
        assert result["score"] == 95

    def test_pricing_single_price_is_partial(self):
        """仅 1 个价格点 → 定价只给部分分（样本少，无法判断价格带）。"""
        data = _full_data()
        data["pricing"] = [{"plan": "Premium", "price": "$3999"}]
        result = assess_competitor_data(data)
        assert "pricing" in result["partial"]
        # 100 - 25(定价满分) + 12(定价部分) = 87
        assert result["score"] == 87

    def test_sentiment_small_sample_is_partial(self):
        """口碑样本量过少（如仅 1 条评论）→ 只给部分分，避免小样本当满分。"""
        data = _full_data()
        data["user_sentiment"] = {
            "avg_rating": 4.0,
            "review_count": 3,
            "top_praise": ["Ok"],
        }
        result = assess_competitor_data(data)
        assert "user_sentiment" in result["partial"]
        # 100 - 20 + 10 = 90
        assert result["score"] == 90

    def test_news_single_rich_item_is_partial(self):
        """仅 1 条带摘要/日期的新闻 → 信息少，只给部分分。"""
        data = _full_data()
        data["latest_news"] = [{"title": "Notion launches AI", "date": "2024-06"}]
        result = assess_competitor_data(data)
        assert "latest_news" in result["partial"]
        # 100 - 10 + 5 = 95
        assert result["score"] == 95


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

    def test_high_score_with_missing_not_labeled_full(self):
        """高分但有缺失维度时不标'完整'（如缺口碑维度 80 分），避免与正文'数据不足'矛盾。"""
        data = _full_data()
        del data["user_sentiment"]  # 缺口碑 → 100 - 20 = 80
        result = assess_competitor_data(data)
        assert result["score"] == 80
        quality = assess_collection_quality({"Notion": data})
        note = format_quality_note(quality)
        assert "基本完整" in note
        # 80 分 + 缺失维度不能再标"完整"
        assert "80%（完整" not in note
        assert "缺失" in note
