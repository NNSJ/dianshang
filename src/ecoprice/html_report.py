"""生成自包含的 HTML 报告（内联 CSS/JS + base64 图表）。"""

from __future__ import annotations

import base64
import html
import json
from pathlib import Path

from .config import PLATFORMS
from .models import SearchReport

PLATFORM_COLORS = {
    "jd": "#e1251b",
    "taobao": "#ff5000",
    "pdd": "#e02e24",
}


def _platform_name(platform: str) -> str:
    return PLATFORMS.get(platform, {}).get("name", platform)


def _embed(path: Path) -> str:
    if not path.exists():
        return ""
    data = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:image/png;base64,{data}"


def _build_charts(report: SearchReport) -> dict[str, str]:
    """生成图表并返回 {名称: dataURI}。"""
    from .viz import (
        platform_price_chart,
        price_comparison_chart,
        price_trend_chart,
        rating_sales_scatter,
        value_score_chart,
    )

    tmp = Path(".ecoprice_charts")
    tmp.mkdir(exist_ok=True)
    charts = {
        "price": price_comparison_chart(report, tmp / "price.png"),
        "platform": platform_price_chart(report, tmp / "platform.png"),
        "value": value_score_chart(report, tmp / "value.png"),
        "scatter": rating_sales_scatter(report, tmp / "scatter.png"),
        "trend": price_trend_chart(report, report.series_map, tmp / "trend.png"),
    }
    return {name: _embed(path) for name, path in charts.items()}


def render_html_report(report: SearchReport, output: Path) -> Path:
    """输出单文件 HTML 报告。"""
    charts = _build_charts(report)
    stats = report.stats
    items_html = []
    for item in report.items[:40]:
        tags = "".join(
            f'<span class="tag">{html.escape(t)}</span>' for t in item.tags
        ) or '<span class="muted">-</span>'
        trend_arrow = ""
        if item.trend:
            arrow = {"up": "▲", "down": "▼", "flat": "—"}.get(item.trend.direction, "")
            trend_arrow = (
                f'<span class="trend {"up" if item.trend.direction == "up" else "down" if item.trend.direction == "down" else "flat"}">'
                f"{arrow} {item.trend.change_pct:+.1f}%</span>"
            )
        offers = ""
        if len(item.offers) > 1:
            chips = "".join(
                f'<span class="chip" style="border-color:{PLATFORM_COLORS.get(o.platform, "#888")}">'
                f'{html.escape(_platform_name(o.platform))} ¥{o.price:.2f}</span>'
                for o in item.offers
            )
            offers = f'<div class="chips">{chips}</div>'
        items_html.append(
            f"""<tr>
  <td class="rank">{item.rank}</td>
  <td>
    <div class="title">{html.escape(item.title)}</div>
    <div class="sub">{html.escape(item.shop_name or "未知店铺")} · 评分 {item.shop_rating:.1f} · 销量 {item.sales:,}</div>
    {offers}
  </td>
  <td class="price">¥{item.price:.2f}</td>
  <td><span class="plat" style="background:{PLATFORM_COLORS.get(item.platform, "#888")}">{html.escape(_platform_name(item.platform))}</span></td>
  <td class="score">{item.value_score:.1f}</td>
  <td>{tags}</td>
  <td>{trend_arrow}</td>
</tr>"""
        )

    compare_rows = []
    for row in report.compares[:15]:
        cells = "".join(
            f'<td class="{"best" if p == row.best_platform else ""}">¥{price:.2f}</td>'
            for p, price in row.prices.items()
        )
        compare_rows.append(
            f'<tr><td>{html.escape(row.title[:40])}</td>{cells}'
            f'<td class="best">¥{row.best_price:.2f}</td>'
            f'<td class="save">省 ¥{row.spread:.2f} ({row.spread_pct:.1f}%)</td></tr>'
        )

    warnings_html = "".join(
        f"<li>{html.escape(w)}</li>" for w in report.warnings
    )

    doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ecoprice 报告 · {html.escape(report.keyword)}</title>
<style>
* {{ box-sizing: border-box; }}
body {{ margin:0; font-family:"Noto Sans CJK SC","PingFang SC","Microsoft YaHei",system-ui,sans-serif;
       background:#f4f6fb; color:#1f2937; }}
.wrap {{ max-width:1180px; margin:0 auto; padding:28px 20px 60px; }}
header {{ background:linear-gradient(120deg,#2563eb,#7c3aed); color:#fff; border-radius:16px; padding:26px 30px; }}
header h1 {{ margin:0 0 6px; font-size:24px; }}
header .meta {{ opacity:.9; font-size:13px; }}
.cards {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(170px,1fr)); gap:14px; margin:20px 0; }}
.card {{ background:#fff; border-radius:14px; padding:16px 18px; box-shadow:0 2px 10px rgba(15,23,42,.07); }}
.card .k {{ font-size:12px; color:#64748b; }}
.card .v {{ font-size:22px; font-weight:700; margin-top:4px; }}
section {{ background:#fff; border-radius:16px; padding:20px 22px; margin:18px 0; box-shadow:0 2px 10px rgba(15,23,42,.06); }}
h2 {{ font-size:17px; margin:0 0 14px; }}
table {{ width:100%; border-collapse:collapse; font-size:13px; }}
th,td {{ padding:9px 10px; border-bottom:1px solid #eef1f6; text-align:left; vertical-align:top; }}
th {{ background:#f8fafc; color:#475569; font-weight:600; position:sticky; top:0; }}
td.rank {{ font-weight:700; color:#2563eb; width:44px; }}
td.price {{ font-weight:700; font-size:15px; white-space:nowrap; }}
td.score {{ font-weight:700; color:#7c3aed; }}
.title {{ font-weight:600; }}
.sub {{ color:#64748b; font-size:12px; margin-top:3px; }}
.plat {{ color:#fff; font-size:11px; padding:2px 7px; border-radius:5px; white-space:nowrap; }}
.tag {{ display:inline-block; background:#eef2ff; color:#4338ca; font-size:11px; padding:2px 7px;
        border-radius:5px; margin:2px 4px 2px 0; }}
.chip {{ display:inline-block; border:1px solid #ccc; border-radius:12px; padding:1px 8px;
         font-size:11px; margin:3px 5px 0 0; color:#475569; }}
.chips {{ margin-top:5px; }}
.best {{ background:#ecfdf5; font-weight:700; color:#047857; }}
.save {{ color:#b45309; font-weight:600; }}
.trend.up {{ color:#dc2626; }} .trend.down {{ color:#16a34a; }} .trend.flat {{ color:#64748b; }}
.muted {{ color:#94a3b8; }}
.charts {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(430px,1fr)); gap:18px; }}
.charts figure {{ margin:0; }}
.charts img {{ width:100%; border-radius:10px; background:#fff; border:1px solid #eef1f6; }}
figcaption {{ font-size:12px; color:#64748b; margin-top:6px; text-align:center; }}
.warn {{ background:#fffbeb; border-left:4px solid #f59e0b; padding:12px 16px; border-radius:8px; font-size:13px; }}
.warn ul {{ margin:6px 0 0; padding-left:18px; }}
</style>
</head>
<body>
<div class="wrap">
<header>
  <h1>《{html.escape(report.keyword)}》价格采集对比报告</h1>
  <div class="meta">生成时间 {html.escape(report.generated_at)} · 平台 {html.escape(" / ".join(_platform_name(p) for p in report.platforms))}</div>
</header>

<div class="cards">
  <div class="card"><div class="k">原始记录</div><div class="v">{stats.get('raw_count', 0)}</div></div>
  <div class="card"><div class="k">清洗后</div><div class="v">{stats.get('cleaned_count', 0)}</div></div>
  <div class="card"><div class="k">去重后商品</div><div class="v">{stats.get('group_count', 0)}</div></div>
  <div class="card"><div class="k">移除重复</div><div class="v">{stats.get('duplicate_removed', 0)}</div></div>
  <div class="card"><div class="k">跨平台同款</div><div class="v">{stats.get('cross_platform_groups', 0)}</div></div>
</div>

<section>
  <h2>商品横向对比（按价格从低到高）</h2>
  <table>
    <thead><tr><th>#</th><th>商品</th><th>价格</th><th>平台</th><th>性价比</th><th>推荐标注</th><th>趋势</th></tr></thead>
    <tbody>{"".join(items_html) or '<tr><td colspan="7" class="muted">无数据</td></tr>'}</tbody>
  </table>
</section>

{"<section><h2>同款跨平台价差（省钱机会）</h2><table><thead><tr><th>商品</th>" + "".join(f"<th>{_platform_name(p)}</th>" for p in report.platforms) + "<th>最低价</th><th>可省</th></tr></thead><tbody>" + "".join(compare_rows) + "</tbody></table></section>" if compare_rows else ""}

<section>
  <h2>价格趋势与分布</h2>
  <div class="charts">
    {"".join(f'<figure><img src="{uri}" alt="{name}"><figcaption>{cap}</figcaption></figure>' for name, uri, cap in [("price", charts.get("price",""), "价格对比"), ("platform", charts.get("platform",""), "平台价格区间"), ("value", charts.get("value",""), "性价比排行"), ("trend", charts.get("trend",""), "价格趋势"), ("scatter", charts.get("scatter",""), "价格-评分分布")] if uri)}
  </div>
</section>

{"<section><h2>运行提示</h2><div class='warn'><ul>" + warnings_html + "</ul></div></section>" if warnings_html else ""}
</div>
</body>
</html>"""
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(doc, encoding="utf-8")
    return output
