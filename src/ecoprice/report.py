"""报告生成：终端表格、CSV、JSON 与 HTML 报告。"""

from __future__ import annotations

import csv
import json
from pathlib import Path

from .config import PLATFORMS
from .models import SearchReport

BOX = "─"


def _display_width(text: str) -> int:
    """中文按 2 列宽度计算，用于表格对齐。"""
    width = 0
    for ch in text:
        width += 2 if ord(ch) > 0x2E80 else 1
    return width


def _pad(text: str, width: int) -> str:
    return text + " " * max(0, width - _display_width(text))


def render_table(report: SearchReport, limit: int = 20, width_title: int = 34) -> str:
    """渲染终端对比表格。"""
    items = report.items[:limit]
    if not items:
        return "（无有效商品数据）"
    headers = ["#", "商品名称", "价格", "平台", "店铺评分", "销量", "性价比", "推荐标注"]
    widths = [3, width_title, 10, 8, 10, 9, 8, 22]
    lines = []
    lines.append("┌" + "┬".join("─" * (w + 2) for w in widths) + "┐")
    lines.append("│" + "│".join(f" {_pad(h, w)} " for h, w in zip(headers, widths)) + "│")
    lines.append("├" + "┼".join("─" * (w + 2) for w in widths) + "┤")
    for item in items:
        platform_name = PLATFORMS.get(item.platform, {}).get("name", item.platform)
        tag_text = ",".join(item.tags[:2]) if item.tags else "-"
        cells = [
            str(item.rank),
            item.title[: width_title - 1] + ("…" if len(item.title) > width_title else ""),
            f"¥{item.price:.2f}",
            platform_name,
            f"{item.shop_rating:.1f}",
            str(item.sales),
            f"{item.value_score:.1f}",
            tag_text,
        ]
        lines.append("│" + "│".join(f" {_pad(c, w)} " for c, w in zip(cells, widths)) + "│")
    lines.append("└" + "┴".join("─" * (w + 2) for w in widths) + "┘")
    return "\n".join(lines)


def render_summary(report: SearchReport) -> str:
    """渲染统计摘要。"""
    stats = report.stats
    out = [
        f"关键词: 《{report.keyword}》    生成时间: {report.generated_at}",
        f"原始记录 {stats.get('raw_count', 0)} 条 → 清洗后 {stats.get('cleaned_count', 0)} 条 "
        f"→ 去重后 {stats.get('group_count', 0)} 款 (移除重复 {stats.get('duplicate_removed', 0)} 条)",
    ]
    if stats.get("cheapest"):
        out.append(f"最低价商品: {stats['cheapest']}")
    if stats.get("best_value"):
        out.append(f"性价比最高: {stats['best_value']}")
    if stats.get("cross_platform_groups"):
        out.append(f"跨平台同款可比对 {stats['cross_platform_groups']} 款")
    return "\n".join(out)


def write_csv(report: SearchReport, path: Path) -> Path:
    """导出 CSV（Excel 友好，UTF-8 BOM）。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh)
        writer.writerow(
            ["排名", "商品名称", "价格", "原价", "平台", "店铺", "店铺评分", "评价数",
             "销量", "性价比得分", "推荐标注", "跨平台价差", "链接", "数据来源", "趋势方向", "趋势幅度%"]
        )
        for item in report.items:
            writer.writerow([
                item.rank,
                item.title,
                f"{item.price:.2f}",
                f"{item.offers[0].price:.2f}" if item.offers else "",
                PLATFORMS.get(item.platform, {}).get("name", item.platform),
                item.shop_name,
                f"{item.shop_rating:.1f}",
                item.review_count,
                item.sales,
                f"{item.value_score:.2f}",
                "|".join(item.tags),
                f"{item.spread:.2f}",
                item.url,
                item.source,
                item.trend.direction if item.trend else "",
                f"{item.trend.change_pct:.2f}" if item.trend else "",
            ])
    return path


def write_json(report: SearchReport, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(report.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return path
