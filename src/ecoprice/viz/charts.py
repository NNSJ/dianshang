"""基于 matplotlib 的图表生成：价格对比、平台均价、性价比雷达、价格趋势。"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager

from ..config import PLATFORMS
from ..models import SearchReport, TrendSummary

_CJK_FAMILIES = [
    "Noto Sans CJK SC",
    "Noto Sans CJK JP",
    "Noto Sans CJK HK",
    "Noto Sans CJK TC",
    "WenQuanYi Zen Hei",
    "WenQuanYi Micro Hei",
]


def _setup_font() -> str:
    """挑选一个可用的中文字体，找不到时回退到默认字体。"""
    available = {f.name for f in font_manager.fontManager.ttflist}
    for family in _CJK_FAMILIES:
        if family in available:
            plt.rcParams["font.sans-serif"] = [family, "DejaVu Sans"]
            plt.rcParams["axes.unicode_minus"] = False
            return family
    plt.rcParams["axes.unicode_minus"] = False
    return "DejaVu Sans"


FONT = _setup_font()
plt.rcParams.update({"figure.dpi": 130, "savefig.dpi": 160, "font.size": 10})


def _platform_color(platform: str) -> str:
    return PLATFORMS.get(platform, {}).get("color", "#5b8def")


def price_comparison_chart(report: SearchReport, path: Path, top_n: int = 15) -> Path:
    """横向条形图：最低 N 个商品的价格对比，按平台着色。"""
    items = report.items[:top_n]
    if not items:
        return _empty_chart(path, "暂无价格对比数据")
    fig, ax = plt.subplots(figsize=(10, max(4, 0.42 * len(items))))
    labels = [f"#{i.rank} {i.title[:22]}" for i in items][::-1]
    values = [i.price for i in items][::-1]
    colors = [_platform_color(i.platform) for i in items][::-1]
    bars = ax.barh(labels, values, color=colors, alpha=0.88, edgecolor="none")
    for bar, item in zip(bars, items[::-1]):
        ax.text(
            bar.get_width() * 1.01,
            bar.get_y() + bar.get_height() / 2,
            f"¥{item.price:.2f}",
            va="center",
            fontsize=9,
            color="#333",
        )
    ax.set_xlabel("价格 (元)")
    ax.set_title(f"《{report.keyword}》价格对比 TOP{len(items)}", fontsize=13, pad=12)
    ax.set_xlim(0, max(values) * 1.18 if values else 1)
    ax.grid(axis="x", alpha=0.25, linestyle="--")
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path


def platform_price_chart(report: SearchReport, path: Path) -> Path:
    """分组柱状图：各平台最低价 / 均价 / 最高价。"""
    stats = report.stats.get("platform_stats", {})
    if not stats:
        return _empty_chart(path, "暂无平台统计数据")
    platforms = list(stats.keys())
    mins = [stats[p]["min_price"] for p in platforms]
    avgs = [stats[p]["avg_price"] for p in platforms]
    maxs = [stats[p]["max_price"] for p in platforms]
    x = range(len(platforms))
    width = 0.26
    fig, ax = plt.subplots(figsize=(8, 4.6))
    ax.bar([i - width for i in x], mins, width, label="最低价", color="#4ecdc4")
    ax.bar(list(x), avgs, width, label="均价", color="#ffb84d")
    ax.bar([i + width for i in x], maxs, width, label="最高价", color="#ff6b6b")
    ax.set_xticks(list(x))
    ax.set_xticklabels([PLATFORMS.get(p, {}).get("name", p) for p in platforms])
    ax.set_ylabel("价格 (元)")
    ax.set_title("各平台价格区间对比", fontsize=13, pad=12)
    ax.legend(frameon=False)
    ax.grid(axis="y", alpha=0.25, linestyle="--")
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path


def value_score_chart(report: SearchReport, path: Path, top_n: int = 12) -> Path:
    """性价比得分条形图，高分用强调色。"""
    items = report.items[:top_n]
    if not items:
        return _empty_chart(path, "暂无性价比数据")
    items = list(reversed(items))
    fig, ax = plt.subplots(figsize=(10, max(4, 0.4 * len(items))))
    labels = [f"#{i.rank} {i.title[:20]}" for i in items]
    scores = [i.value_score for i in items]
    colors = ["#2ec4b6" if s >= 80 else "#a9c6e8" for s in scores]
    bars = ax.barh(labels, scores, color=colors, edgecolor="none")
    for bar, item in zip(bars, items):
        ax.text(
            bar.get_width() + 0.6,
            bar.get_y() + bar.get_height() / 2,
            f"{item.value_score:.1f}",
            va="center",
            fontsize=9,
            color="#333",
        )
    ax.set_xlim(0, 105)
    ax.set_xlabel("性价比综合得分 (0-100)")
    ax.set_title("性价比推荐排行", fontsize=13, pad=12)
    ax.grid(axis="x", alpha=0.25, linestyle="--")
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path


def price_trend_chart(
    report: SearchReport,
    series_map: dict[str, list[tuple[str, float]]],
    path: Path,
) -> Path:
    """价格趋势图：按平台聚合的均价走势 + 单品走势。"""
    if not series_map:
        return _empty_chart(path, "暂无价格趋势数据")
    from ..core.trend import platform_trend

    platform_series = platform_trend(series_map)
    fig, ax = plt.subplots(figsize=(10, 5))
    for platform, points in platform_series.items():
        if not points:
            continue
        dates = [p[0] for p in points]
        values = [p[1] for p in points]
        ax.plot(dates, values, marker="o", markersize=3.5, linewidth=2,
                label=PLATFORMS.get(platform, {}).get("name", platform),
                color=_platform_color(platform))
    ax.set_ylabel("平均价格 (元)")
    ax.set_title(f"《{report.keyword}》平台价格趋势", fontsize=13, pad=12)
    ax.legend(frameon=False)
    ax.grid(alpha=0.25, linestyle="--")
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    fig.autofmt_xdate(rotation=30)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path


def rating_sales_scatter(report: SearchReport, path: Path) -> Path:
    """散点图：价格 vs 店铺评分，点大小表示销量。"""
    if not report.items:
        return _empty_chart(path, "暂无散点数据")
    fig, ax = plt.subplots(figsize=(8.5, 5.2))
    for item in report.items:
        ax.scatter(
            item.price,
            item.shop_rating,
            s=max(24, min(600, item.sales / 12)),
            alpha=0.6,
            color=_platform_color(item.platform),
            edgecolors="white",
            linewidths=0.8,
        )
    ax.set_xlabel("价格 (元)")
    ax.set_ylabel("店铺评分")
    ax.set_title("价格 - 评分分布（气泡大小=销量）", fontsize=13, pad=12)
    ax.grid(alpha=0.25, linestyle="--")
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    handles = [
        plt.Line2D([], [], marker="o", linestyle="", color=_platform_color(p), label=PLATFORMS.get(p, {}).get("name", p))
        for p in report.platforms
        if any(i.platform == p for i in report.items)
    ]
    if handles:
        ax.legend(handles=handles, frameon=False)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path


def _empty_chart(path: Path, message: str) -> Path:
    fig, ax = plt.subplots(figsize=(7, 3.2))
    ax.text(0.5, 0.5, message, ha="center", va="center", fontsize=13, color="#999")
    ax.axis("off")
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path
