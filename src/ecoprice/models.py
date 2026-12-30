"""领域模型：商品、清洗后商品、商品簇（跨平台聚合）与排名结果。"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field, asdict
from datetime import date, datetime
from typing import Any


@dataclass
class Product:
    """采集器产出的原始商品记录（未清洗）。"""

    platform: str
    product_id: str
    title: str
    url: str
    price: float
    sales: int = 0
    shop_name: str = ""
    shop_rating: float = 0.0
    review_count: int = 0
    original_price: float | None = None
    image: str | None = None
    tags: list[str] = field(default_factory=list)
    source: str = "live"  # live=真实抓取, offline=离线仿真
    raw: dict[str, Any] = field(default_factory=dict)
    clean_title: str = ""  # 剥离营销词后的标题，用于展示与同款判定

    @property
    def uid(self) -> str:
        return f"{self.platform}:{self.product_id}"

    @property
    def discount(self) -> float:
        """折扣率，0 表示无原价信息。"""
        if not self.original_price or self.original_price <= 0:
            return 0.0
        return max(0.0, 1 - self.price / self.original_price)


@dataclass
class Offer:
    """一个平台上的具体报价（去重后归属于某个商品簇）。"""

    platform: str
    product_id: str
    title: str
    url: str
    price: float
    sales: int
    shop_name: str
    shop_rating: float
    review_count: int
    image: str | None = None
    source: str = "live"
    tags: list[str] = field(default_factory=list)
    clean_title: str = ""

    @property
    def uid(self) -> str:
        return f"{self.platform}:{self.product_id}"


@dataclass
class ProductGroup:
    """跨平台同款商品聚合（去重产物）。"""

    key: str
    title: str
    offers: list[Offer] = field(default_factory=list)

    @property
    def best(self) -> Offer:
        return min(self.offers, key=lambda o: o.price)

    @property
    def max_spread(self) -> float:
        prices = [o.price for o in self.offers]
        return max(prices) - min(prices)

    @property
    def platforms(self) -> list[str]:
        return sorted({o.platform for o in self.offers})


@dataclass
class TrendPoint:
    """价格趋势的一个时间点。"""

    date: str
    price: float
    platform: str
    product_id: str
    title: str
    synthetic: bool = False


@dataclass
class TrendSummary:
    """单个商品的价格趋势摘要。"""

    uid: str
    title: str
    platform: str
    current: float
    low: float
    high: float
    avg: float
    change_pct: float
    direction: str  # up / down / flat
    volatility: float
    samples: int
    synthetic: bool = False


@dataclass
class RankedItem:
    """排序 + 打分之后的最终条目。"""

    rank: int
    key: str
    title: str
    price: float
    platform: str
    product_id: str
    url: str
    shop_name: str
    shop_rating: float
    review_count: int
    sales: int
    image: str | None
    source: str
    value_score: float
    tags: list[str] = field(default_factory=list)
    offers: list[Offer] = field(default_factory=list)
    spread: float = 0.0
    best_platform: str = ""
    trend: TrendSummary | None = None

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["trend"] = asdict(self.trend) if self.trend else None
        data["offers"] = [asdict(o) for o in self.offers]
        return data


@dataclass
class CompareRow:
    """同一商品在不同平台上的横向对比行。"""

    key: str
    title: str
    prices: dict[str, float]
    best_platform: str
    best_price: float
    spread: float
    spread_pct: float


@dataclass
class SearchReport:
    """一次完整采集流程的产物。"""

    keyword: str
    generated_at: str
    platforms: list[str]
    items: list[RankedItem]
    compares: list[CompareRow]
    trends: list[TrendSummary]
    stats: dict[str, Any]
    warnings: list[str] = field(default_factory=list)
    series_map: dict[str, list[tuple[str, float]]] = field(default_factory=dict, repr=False)
    stages: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "keyword": self.keyword,
            "generated_at": self.generated_at,
            "platforms": self.platforms,
            "stats": self.stats,
            "warnings": self.warnings,
            "stages": self.stages,
            "items": [i.to_dict() for i in self.items],
            "compares": [asdict(c) for c in self.compares],
            "trends": [asdict(t) for t in self.trends],
            "trend_series": self.trend_series(),
        }

    def trend_series(self) -> dict[str, Any]:
        """导出可直接绘图的紧凑趋势数据：平台级均价 + 单品级价格。"""
        from .core.trend import platform_trend

        platform_data = {
            platform: [[day, price] for day, price in points]
            for platform, points in platform_trend(self.series_map).items()
        }
        items_data = []
        for item in self.items[:10]:
            points = self.series_map.get(f"{item.platform}:{item.product_id}", [])
            if points:
                items_data.append(
                    {
                        "uid": f"{item.platform}:{item.product_id}",
                        "title": item.title,
                        "platform": item.platform,
                        "points": [[day, price] for day, price in points],
                    }
                )
        return {"platform": platform_data, "items": items_data}

    @staticmethod
    def from_dict(data: dict[str, Any]) -> "SearchReport":
        items = []
        for raw in data.get("items", []):
            offers = [Offer(**o) for o in raw.pop("offers", [])]
            trend = TrendSummary(**raw.pop("trend")) if raw.get("trend") else None
            items.append(RankedItem(offers=offers, trend=trend, **raw))
        compares = [CompareRow(**c) for c in data.get("compares", [])]
        trends = [TrendSummary(**t) for t in data.get("trends", [])]
        return SearchReport(
            keyword=data.get("keyword", ""),
            generated_at=data.get("generated_at", ""),
            platforms=data.get("platforms", []),
            items=items,
            compares=compares,
            trends=trends,
            stats=data.get("stats", {}),
            warnings=data.get("warnings", []),
            series_map={},
        )


def slugify(text: str) -> str:
    digest = hashlib.md5(text.encode("utf-8")).hexdigest()[:8]
    safe = "".join(ch if ch.isalnum() else "-" for ch in text).strip("-")
    return f"{safe or 'kw'}-{digest}"


def today_str() -> str:
    return date.today().isoformat()


def now_str() -> str:
    return datetime.now().isoformat(timespec="seconds")
