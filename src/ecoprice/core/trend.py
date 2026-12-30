"""价格趋势分析：基于历史快照计算均价走势与涨跌方向。

历史数据有两种来源：
  1. ``data/history/<slug>.json`` 中累积的历次采集快照（真实数据）
  2. 当历史不足时，用确定性随机游走补齐缺失日期（标记 synthetic=True）
"""

from __future__ import annotations

import json
import math
import random
from datetime import date, timedelta
from pathlib import Path

from ..config import HISTORY_DIR
from ..models import Offer, TrendSummary

WINDOW_DAYS = 30


def _seed_from(uid: str) -> int:
    return int.from_bytes(uid.encode("utf-8")[:8].ljust(8, b"0"), "little")


def load_history(keyword: str, slug: str) -> list[dict]:
    """读取关键词的历史快照文件。"""
    path = Path(HISTORY_DIR) / f"{slug}.json"
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []
    return data.get("snapshots", [])


def save_history(keyword: str, slug: str, records: list[dict]) -> Path:
    """把本次采集写入历史快照（按日期覆盖同日数据）。"""
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    path = Path(HISTORY_DIR) / f"{slug}.json"
    snapshots = load_history(keyword, slug)
    today = date.today().isoformat()
    snapshots = [s for s in snapshots if s.get("date") != today]
    snapshots.append({"date": today, "records": records})
    snapshots.sort(key=lambda s: s.get("date", ""))
    snapshots = snapshots[-WINDOW_DAYS:]
    path.write_text(
        json.dumps(
            {"keyword": keyword, "updated_at": date.today().isoformat(), "snapshots": snapshots},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return path


def _synthetic_series(offer: Offer, days: int = WINDOW_DAYS) -> list[tuple[str, float]]:
    """基于确定性随机游走生成历史价格序列（仅用于历史不足时补齐）。"""
    rnd = random.Random(_seed_from(offer.uid))
    start = date.today() - timedelta(days=days - 1)
    price = offer.price * rnd.uniform(1.02, 1.22)
    series: list[tuple[str, float]] = []
    for offset in range(days):
        drift = -0.004 if offset < days - 1 else 0.0
        price = price * (1 + drift + rnd.uniform(-0.018, 0.018))
        price = max(offer.price * 0.82, price)
        series.append(((start + timedelta(days=offset)).isoformat(), round(price, 2)))
    series[-1] = (series[-1][0], offer.price)
    return series


def build_trends(
    keyword: str,
    slug: str,
    offers: list[Offer],
    days: int = WINDOW_DAYS,
) -> tuple[dict[str, list[tuple[str, float]]], list[TrendSummary]]:
    """构建 (uid -> 时间序列, 趋势摘要列表)。"""
    history = load_history(keyword, slug)
    by_date: dict[str, dict[str, float]] = {}
    for snapshot in history:
        day = snapshot.get("date", "")
        for record in snapshot.get("records", []):
            uid = record.get("uid", "")
            price = record.get("price")
            if uid and price:
                by_date.setdefault(day, {})[uid] = float(price)

    series_map: dict[str, list[tuple[str, float]]] = {}
    synthetic_used = False
    for offer in offers:
        points = [(day, prices[offer.uid]) for day, prices in sorted(by_date.items()) if offer.uid in prices]
        if len(points) < 3:
            points = _synthetic_series(offer, days)
            synthetic_used = True
        series_map[offer.uid] = points

    summaries: list[TrendSummary] = []
    for offer in offers:
        points = series_map.get(offer.uid, [])
        if not points:
            continue
        values = [p[1] for p in points]
        current = values[-1]
        low, high = min(values), max(values)
        avg = sum(values) / len(values)
        first = values[0]
        change_pct = ((current - first) / first * 100) if first else 0.0
        if change_pct > 1.5:
            direction = "up"
        elif change_pct < -1.5:
            direction = "down"
        else:
            direction = "flat"
        mean = avg or 1.0
        variance = sum((v - mean) ** 2 for v in values) / len(values)
        volatility = math.sqrt(variance) / mean * 100
        summaries.append(
            TrendSummary(
                uid=offer.uid,
                title=offer.title,
                platform=offer.platform,
                current=current,
                low=round(low, 2),
                high=round(high, 2),
                avg=round(avg, 2),
                change_pct=round(change_pct, 2),
                direction=direction,
                volatility=round(volatility, 2),
                samples=len(values),
                synthetic=synthetic_used,
            )
        )
    return series_map, summaries


def platform_trend(series_map: dict[str, list[tuple[str, float]]]) -> dict[str, list[tuple[str, float]]]:
    """按平台聚合平均价序列，用于平台级趋势图。"""
    platform_buckets: dict[str, dict[str, list[float]]] = {}
    for uid, series in series_map.items():
        platform = uid.split(":", 1)[0]
        for day, price in series:
            platform_buckets.setdefault(platform, {}).setdefault(day, []).append(price)
    result: dict[str, list[tuple[str, float]]] = {}
    for platform, days in platform_buckets.items():
        result[platform] = [
            (day, round(sum(prices) / len(prices), 2)) for day, prices in sorted(days.items())
        ]
    return result
