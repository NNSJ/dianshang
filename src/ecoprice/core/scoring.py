"""性价比评分与推荐标注。"""

from __future__ import annotations

import math

from ..config import SETTINGS
from ..models import Offer, ProductGroup


def _norm(value: float, low: float, high: float, invert: bool = False) -> float:
    """线性归一化到 0~1；invert=True 表示越小越好。"""
    if high - low < 1e-9:
        return 1.0
    ratio = (value - low) / (high - low)
    ratio = min(1.0, max(0.0, ratio))
    return 1 - ratio if invert else ratio


def _log_norm(value: float, low: float, high: float) -> float:
    """销量类长尾指标用对数压缩后再归一化。"""
    if value <= 0:
        return 0.0
    l, h = math.log1p(max(0.0, low)), math.log1p(high)
    if h - l < 1e-9:
        return 1.0
    return min(1.0, max(0.0, (math.log1p(value) - l) / (h - l)))


def score_groups(groups: list[ProductGroup], weights: dict[str, float] | None = None) -> list[float]:
    """为每个商品簇计算 0~100 的性价比综合分。"""
    if not groups:
        return []
    w = weights or SETTINGS.weights
    prices = [g.best.price for g in groups]
    sales = [max((o.sales for o in g.offers), default=0) for g in groups]
    ratings = [max((o.shop_rating for o in g.offers), default=0.0) for g in groups]
    p_low, p_high = min(prices), max(prices)
    s_low, s_high = min(sales), max(sales)
    r_low, r_high = min(ratings), max(ratings)

    scores: list[float] = []
    for idx, group in enumerate(groups):
        price_part = _norm(prices[idx], p_low, p_high, invert=True)
        sales_part = _log_norm(sales[idx], s_low, s_high)
        rating_part = _norm(ratings[idx], r_low, r_high)
        total = (
            w.get("price", 0.5) * price_part
            + w.get("sales", 0.25) * sales_part
            + w.get("rating", 0.25) * rating_part
        )
        scores.append(round(total * 100, 2))
    return scores


def tag_offers(
    groups: list[ProductGroup],
    scores: list[float],
    prices: list[float],
) -> list[list[str]]:
    """生成推荐标注（最低价/高性价比/口碑之选/多平台更优/销量王）。"""
    if not groups:
        return []
    lowest = min(prices)
    best_index = prices.index(lowest)
    max_sales = max((max((o.sales for o in g.offers), default=0) for g in groups), default=0)
    tags: list[list[str]] = []
    for idx, group in enumerate(groups):
        item_tags: list[str] = []
        best = group.best
        if idx == best_index:
            item_tags.append("全网最低价")
        if scores[idx] >= SETTINGS.min_score_for_tag:
            item_tags.append("高性价比")
        if best.shop_rating >= SETTINGS.high_rating:
            item_tags.append("口碑之选")
        if max_sales and best.sales >= max_sales:
            item_tags.append("销量王")
        if len(group.platforms) >= 2 and group.max_spread > 0:
            item_tags.append(f"跨平台省{group.max_spread:.0f}元")
        tags.append(item_tags)
    return tags


def best_value_pick(groups: list[ProductGroup], scores: list[float]) -> int | None:
    """返回性价比最高的簇索引。"""
    if not scores:
        return None
    return max(range(len(scores)), key=lambda i: scores[i])


def offer_summary(offer: Offer) -> str:
    """给报价生成简短摘要，用于表格与提示。"""
    bits = [f"{offer.shop_name or '未知店铺'}({offer.shop_rating:.1f}分)"]
    if offer.sales:
        bits.append(f"月销{offer.sales}")
    return " / ".join(bits)
