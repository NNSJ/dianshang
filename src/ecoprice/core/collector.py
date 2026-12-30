"""采集编排：并发调度平台适配器，处理降级、清洗、去重、打分与趋势。"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from ..config import FetchConfig
from ..models import CompareRow, Product, RankedItem, SearchReport
from ..providers.base import REGISTRY
from ..providers.http_client import BlockedError, HttpClient
from ..providers.simulator import simulate_products
from . import cleaner, dedup, scoring, trend
from ..models import slugify

LOGGER = logging.getLogger("ecoprice.collector")


def _product_to_dict(product: Product) -> dict:
    return {
        "platform": product.platform,
        "product_id": product.product_id,
        "title": product.title,
        "clean_title": product.clean_title,
        "price": product.price,
        "sales": product.sales,
        "shop_name": product.shop_name,
        "shop_rating": product.shop_rating,
        "source": product.source,
    }


def _collect_one(
    platform: str,
    cfg: FetchConfig,
    client: HttpClient,
) -> tuple[str, list[Product], str]:
    """采集单个平台，返回 (平台, 商品列表, 数据来源)。"""
    if cfg.offline:
        return platform, simulate_products(cfg.keyword, platform, cfg.limit), "offline"

    provider = REGISTRY.get(platform, client)
    try:
        products = provider.search(cfg.keyword, cfg.pages, cfg.limit)
        if products:
            return platform, products, "live"
        raise BlockedError("适配器返回空结果")
    except Exception as exc:  # noqa: BLE001 - 平台异常统一降级
        LOGGER.warning("[%s] 真实抓取失败(%s)，降级为离线仿真数据", platform, exc)
        if not cfg.fallback:
            raise
        return platform, simulate_products(cfg.keyword, platform, cfg.limit), "offline"


def collect(cfg: FetchConfig) -> tuple[list[Product], list[str], list[str]]:
    """并发采集所有平台。返回 (商品, 警告, 各平台来源)。"""
    warnings: list[str] = []
    sources: dict[str, str] = {}
    client = HttpClient(
        timeout=cfg.timeout,
        retries=cfg.retries,
        delay=cfg.delay,
        cookie=cfg.cookie,
        verbose=cfg.verbose,
    )
    products: list[Product] = []

    platforms = [p for p in cfg.platforms if p in REGISTRY.keys()]
    with ThreadPoolExecutor(max_workers=max(1, len(platforms))) as pool:
        futures = {pool.submit(_collect_one, p, cfg, client): p for p in platforms}
        for future, platform in futures.items():
            try:
                _, items, source = future.result()
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"[{platform}] 采集失败: {exc}")
                continue
            sources[platform] = source
            if source == "offline":
                warnings.append(f"[{platform}] 使用离线仿真数据（真实抓取被平台风控拦截）")
            products.extend(items)

    client.session.close()
    return products, warnings, [f"{k}:{v}" for k, v in sources.items()]


def build_report(cfg: FetchConfig) -> SearchReport:
    """执行完整流程并生成 SearchReport。"""
    raw_products, warnings, sources = collect(cfg)
    cleaned, dropped = cleaner.clean_all(raw_products)
    if dropped:
        warnings.append(f"清洗阶段丢弃 {len(dropped)} 条无效记录")
    stages: dict = {
        "raw": [_product_to_dict(p) for p in raw_products[:30]],
        "cleaned": [_product_to_dict(p) for p in cleaned[:30]],
        "dropped": dropped[:12],
        "sources": sources,
    }

    if cfg.min_price is not None:
        cleaned = [p for p in cleaned if p.price >= cfg.min_price]
    if cfg.max_price is not None:
        cleaned = [p for p in cleaned if p.price <= cfg.max_price]

    groups = dedup.group_products(cleaned, threshold=0.62)
    if not groups:
        return SearchReport(
            keyword=cfg.keyword,
            generated_at=datetime.now().isoformat(timespec="seconds"),
            platforms=cfg.platforms,
            items=[],
            compares=[],
            trends=[],
            stats={"raw": len(raw_products), "cleaned": 0, "grouped": 0},
            warnings=warnings + ["未获得任何有效商品数据"],
            series_map={},
        )

    prices = [g.best.price for g in groups]
    scores = scoring.score_groups(groups, cfg.weights)
    tag_sets = scoring.tag_offers(groups, scores, prices)

    slug = slugify(cfg.keyword)
    all_offers = [offer for g in groups for offer in g.offers]
    series_map, trend_summaries = trend.build_trends(
        cfg.keyword, slug, all_offers, days=cfg.history_days
    )
    trend_by_uid = {t.uid: t for t in trend_summaries}

    items: list[RankedItem] = []
    for idx, group in enumerate(groups):
        best = group.best
        items.append(
            RankedItem(
                rank=0,
                key=group.key,
                title=group.title,
                price=best.price,
                platform=best.platform,
                product_id=best.product_id,
                url=best.url,
                shop_name=best.shop_name,
                shop_rating=best.shop_rating,
                review_count=best.review_count,
                sales=best.sales,
                image=best.image,
                source=best.source,
                value_score=scores[idx],
                tags=tag_sets[idx],
                offers=group.offers,
                spread=round(group.max_spread, 2),
                best_platform=best.platform,
                trend=trend_by_uid.get(best.uid),
            )
        )

    items.sort(key=lambda i: (i.price, -i.value_score))
    for position, item in enumerate(items, start=1):
        item.rank = position

    compares: list[CompareRow] = []
    for group in groups:
        if len(group.platforms) < 2:
            continue
        price_map = {}
        for offer in group.offers:
            price_map.setdefault(offer.platform, offer.price)
        best_platform = min(price_map, key=lambda p: price_map[p])
        best_price = price_map[best_platform]
        spread = max(price_map.values()) - best_price
        compares.append(
            CompareRow(
                key=group.key,
                title=group.title,
                prices=price_map,
                best_platform=best_platform,
                best_price=best_price,
                spread=round(spread, 2),
                spread_pct=round(spread / best_price * 100, 2) if best_price else 0.0,
            )
        )
    compares.sort(key=lambda c: c.spread, reverse=True)

    trend.save_history(
        cfg.keyword,
        slug,
        [
            {"uid": offer.uid, "price": offer.price, "title": offer.title, "platform": offer.platform}
            for offer in all_offers
        ],
    )

    platform_stats = {}
    for platform in cfg.platforms:
        items_on_platform = [p for p in cleaned if p.platform == platform]
        if items_on_platform:
            platform_stats[platform] = {
                "count": len(items_on_platform),
                "min_price": min(p.price for p in items_on_platform),
                "max_price": max(p.price for p in items_on_platform),
                "avg_price": round(sum(p.price for p in items_on_platform) / len(items_on_platform), 2),
                "avg_rating": round(
                    sum(p.shop_rating for p in items_on_platform) / len(items_on_platform), 2
                ),
                "total_sales": sum(p.sales for p in items_on_platform),
            }

    stats = {
        "raw_count": len(raw_products),
        "cleaned_count": len(cleaned),
        "group_count": len(groups),
        "duplicate_removed": len(cleaned) - len(groups),
        "sources": sources,
        "platform_stats": platform_stats,
        "best_value": items[0].title if items else None,
        "cheapest": min(items, key=lambda i: i.price).title if items else None,
        "cross_platform_groups": len(compares),
    }

    return SearchReport(
        keyword=cfg.keyword,
        generated_at=datetime.now().isoformat(timespec="seconds"),
        platforms=cfg.platforms,
        items=items,
        compares=compares,
        trends=trend_summaries,
        stats=stats,
        warnings=warnings,
        series_map=series_map,
        stages=stages,
    )
