"""核心逻辑单元测试：清洗、去重、评分、趋势、端到端流程。"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pytest  # noqa: E402

from ecoprice.config import FetchConfig  # noqa: E402
from ecoprice.core import cleaner, dedup, scoring, trend  # noqa: E402
from ecoprice.core.collector import build_report  # noqa: E402
from ecoprice.models import Offer, Product  # noqa: E402
from ecoprice.providers.simulator import simulate_products  # noqa: E402


# --------------------------------------------------------------------------- #
# 清洗
# --------------------------------------------------------------------------- #
def test_parse_price_variants():
    assert cleaner.parse_price("¥1,299.00") == 1299.0
    assert cleaner.parse_price("￥88") == 88.0
    assert cleaner.parse_price(199.9) == 199.9
    assert cleaner.parse_price("无") == 0.0


def test_parse_sales_variants():
    assert cleaner.parse_sales("1.2万+ 人付款") == 12000
    assert cleaner.parse_sales("已有233人评价") == 233
    assert cleaner.parse_sales("5000+") == 5000


def test_parse_rating():
    assert cleaner.parse_rating("4.9分") == 4.9
    assert cleaner.parse_rating("店铺评分 4.5") == 4.5
    assert cleaner.parse_rating("") == 0.0


def test_clean_title_removes_marketing_noise():
    cleaned = cleaner.clean_title("【正品包邮】小米 无线耳机 官方旗舰店 降噪版")
    assert "正品" not in cleaned and "包邮" not in cleaned
    assert "小米" in cleaned and "无线耳机" in cleaned


def test_clean_title_removes_compound_promo_phrases():
    cleaned = cleaner.clean_title("【京东自营】华为 手机 新品上市 5G全网通")
    assert "京东自营" not in cleaned and "新品上市" not in cleaned
    assert "华为" in cleaned and "手机" in cleaned


def test_clean_title_keeps_meaningful_grade_suffix():
    """'旗舰版' 是有效规格名，不能被当成营销词剥掉。"""
    cleaned = cleaner.clean_title("联想 无线耳机 空间音频 旗舰版 B6")
    assert "旗舰版" in cleaned


def test_normalize_product_rejects_missing_price():
    product = Product(platform="jd", product_id="1", title="测试", url="", price=0)
    assert cleaner.normalize_product(product) is None


def test_normalize_product_drops_inconsistent_original_price():
    product = Product(platform="jd", product_id="1", title="测试", url="", price=100, original_price=50)
    result = cleaner.normalize_product(product)
    assert result is not None and result.original_price is None


# --------------------------------------------------------------------------- #
# 去重
# --------------------------------------------------------------------------- #
def test_similarity_same_product_high():
    a = "小米 无线耳机 主动降噪 专业版 A9"
    b = "小米 无线耳机主动降噪专业版 A9"
    assert dedup.similarity(a, b) > 0.62


def test_similarity_different_products_low():
    assert dedup.similarity("小米 无线耳机 A9", "格力 空调 变频冷暖 E5") < 0.4


def test_group_products_merges_same_item_across_platforms():
    products = [
        Product(platform="jd", product_id="1", title="小米 无线耳机 降噪版 A9", url="u1", price=199, sales=100),
        Product(platform="pdd", product_id="2", title="小米无线耳机降噪版A9", url="u2", price=159, sales=200),
        Product(platform="taobao", product_id="3", title="格力 空调 变频 E5", url="u3", price=2999, sales=50),
    ]
    groups = dedup.group_products(products)
    assert len(groups) == 2
    merged = next(g for g in groups if len(g.offers) == 2)
    assert merged.best.price == 159
    assert set(merged.platforms) == {"jd", "pdd"}


# --------------------------------------------------------------------------- #
# 评分
# --------------------------------------------------------------------------- #
def _groups():
    products = [
        Product(platform="jd", product_id="1", title="廉价款 耳机 A", url="u", price=50, sales=100, shop_rating=4.5),
        Product(platform="taobao", product_id="2", title="中端款 耳机 B", url="u", price=200, sales=5000, shop_rating=4.9),
        Product(platform="pdd", product_id="3", title="高端款 耳机 C", url="u", price=800, sales=50, shop_rating=4.2),
    ]
    return dedup.group_products(products)


def test_score_prefers_cheap_popular_item():
    groups = _groups()
    scores = scoring.score_groups(groups)
    best_index = scoring.best_value_pick(groups, scores)
    assert groups[best_index].best.price == 50


def test_tags_include_lowest_price():
    groups = _groups()
    scores = scoring.score_groups(groups)
    prices = [g.best.price for g in groups]
    tags = scoring.tag_offers(groups, scores, prices)
    assert "全网最低价" in tags[prices.index(min(prices))]


# --------------------------------------------------------------------------- #
# 趋势
# --------------------------------------------------------------------------- #
def test_trend_direction_detection(tmp_path, monkeypatch):
    monkeypatch.setattr(trend, "HISTORY_DIR", tmp_path)
    offer = Offer(platform="jd", product_id="p1", title="测试商品", url="u", price=100,
                  sales=10, shop_name="s", shop_rating=4.5, review_count=10)
    _, summaries = trend.build_trends("关键词", "slug", [offer], days=10)
    assert len(summaries) == 1
    assert summaries[0].direction in {"up", "down", "flat"}
    assert summaries[0].samples == 10


def test_platform_trend_aggregates():
    series = {
        "jd:a": [("2024-01-01", 10.0), ("2024-01-02", 12.0)],
        "pdd:b": [("2024-01-01", 20.0), ("2024-01-02", 22.0)],
    }
    result = trend.platform_trend(series)
    assert result["jd"] == [("2024-01-01", 10.0), ("2024-01-02", 12.0)]
    assert result["pdd"] == [("2024-01-01", 20.0), ("2024-01-02", 22.0)]


# --------------------------------------------------------------------------- #
# 端到端
# --------------------------------------------------------------------------- #
def test_build_report_end_to_end(tmp_path, monkeypatch):
    monkeypatch.setattr(trend, "HISTORY_DIR", tmp_path / "history")
    cfg = FetchConfig(keyword="无线耳机", platforms=["jd", "taobao", "pdd"],
                      limit=15, offline=True, verbose=False)
    report = build_report(cfg)

    assert report.keyword == "无线耳机"
    assert report.items, "应产出商品"
    assert report.stats["raw_count"] > 0
    assert report.stats["group_count"] <= report.stats["cleaned_count"]

    prices = [i.price for i in report.items]
    assert prices == sorted(prices), "商品应按价格从低到高排序"
    assert [i.rank for i in report.items] == list(range(1, len(report.items) + 1))
    assert all(0 <= i.value_score <= 100 for i in report.items)


def test_build_report_price_filter(tmp_path, monkeypatch):
    monkeypatch.setattr(trend, "HISTORY_DIR", tmp_path / "history")
    cfg = FetchConfig(keyword="耳机", platforms=["jd"], limit=20, offline=True,
                      min_price=50, max_price=200, verbose=False)
    report = build_report(cfg)
    assert all(50 <= i.price <= 200 for i in report.items)


def test_report_serialisation_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(trend, "HISTORY_DIR", tmp_path / "history")
    cfg = FetchConfig(keyword="耳机", platforms=["jd"], limit=10, offline=True, verbose=False)
    report = build_report(cfg)
    from ecoprice.models import SearchReport

    restored = SearchReport.from_dict(report.to_dict())
    assert len(restored.items) == len(report.items)
    assert restored.keyword == report.keyword
    assert restored.items[0].title == report.items[0].title


def test_simulator_is_deterministic():
    first = simulate_products("无线耳机", "jd", 10)
    second = simulate_products("无线耳机", "jd", 10)
    assert [p.product_id for p in first] == [p.product_id for p in second]
    assert [p.price for p in first] == [p.price for p in second]


def test_simulator_platforms_share_archetypes():
    jd = simulate_products("无线耳机", "jd", 30)
    pdd = simulate_products("无线耳机", "pdd", 30)
    jd_titles = {p.title for p in jd}
    pdd_titles = {p.title for p in pdd}
    assert jd_titles & pdd_titles, "跨平台应存在同款商品以验证去重"


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))
