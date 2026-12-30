"""命令行入口：search / compare / trend / report / serve / demo。"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from .config import DEFAULT_WEIGHTS, OUTPUT_DIR, PLATFORMS, PLATFORM_ORDER, FetchConfig
from .core.collector import build_report
from .core.trend import build_trends, platform_trend
from .models import SearchReport, slugify
from .report import render_summary, render_table, write_csv, write_json

LOGGER = logging.getLogger("ecoprice")


def _setup_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.INFO if verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )


def _parse_platforms(value: str) -> list[str]:
    platforms = [p.strip().lower() for p in value.split(",") if p.strip()]
    unknown = [p for p in platforms if p not in PLATFORM_ORDER]
    if unknown:
        raise argparse.ArgumentTypeError(f"未知平台: {', '.join(unknown)}（可选 {', '.join(PLATFORM_ORDER)}）")
    return platforms


def _build_config(args: argparse.Namespace) -> FetchConfig:
    weights = dict(DEFAULT_WEIGHTS)
    if getattr(args, "weight_price", None) is not None:
        weights["price"] = args.weight_price
    if getattr(args, "weight_sales", None) is not None:
        weights["sales"] = args.weight_sales
    if getattr(args, "weight_rating", None) is not None:
        weights["rating"] = args.weight_rating
    return FetchConfig(
        keyword=args.keyword,
        platforms=_parse_platforms(args.platforms),
        pages=args.pages,
        limit=args.limit,
        timeout=args.timeout,
        delay=args.delay,
        retries=args.retries,
        offline=args.offline,
        fallback=not args.no_fallback,
        weights=weights,
        min_price=args.min_price,
        max_price=args.max_price,
        sort=args.sort,
        with_trend=True,
        history_days=args.history_days,
        verbose=args.verbose,
    )


def _save_outputs(report: SearchReport, args: argparse.Namespace) -> dict[str, Path]:
    outdir = Path(args.outdir) if args.outdir else OUTPUT_DIR
    outdir.mkdir(parents=True, exist_ok=True)
    slug = slugify(report.keyword)
    paths = {
        "json": write_json(report, outdir / f"{slug}.json"),
        "csv": write_csv(report, outdir / f"{slug}.csv"),
    }
    if not args.no_charts:
        from .viz import (
            platform_price_chart,
            price_comparison_chart,
            price_trend_chart,
            rating_sales_scatter,
            value_score_chart,
        )

        chart_dir = outdir / "charts"
        series_map = report.series_map or _rebuild_series(report)
        paths["price_chart"] = price_comparison_chart(report, chart_dir / "price_comparison.png")
        paths["platform_chart"] = platform_price_chart(report, chart_dir / "platform_price.png")
        paths["value_chart"] = value_score_chart(report, chart_dir / "value_score.png")
        paths["scatter_chart"] = rating_sales_scatter(report, chart_dir / "rating_sales.png")
        paths["trend_chart"] = price_trend_chart(report, series_map, chart_dir / "price_trend.png")
    return paths


def _rebuild_series(report: SearchReport) -> dict[str, list[tuple[str, float]]]:
    """从报告的趋势摘要重建平台级序列，用于绘图。"""
    series: dict[str, list[tuple[str, float]]] = {}
    for item in report.items:
        if not item.trend:
            continue
        series.setdefault(item.trend.uid, []).append(
            (report.generated_at[:10], item.trend.current)
        )
    return series


# --------------------------------------------------------------------------- #
# 子命令
# --------------------------------------------------------------------------- #
def cmd_search(args: argparse.Namespace) -> int:
    _setup_logging(args.verbose)
    cfg = _build_config(args)
    report = build_report(cfg)
    paths = _save_outputs(report, args)

    if args.format == "json":
        print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    elif args.format == "csv":
        print(f"CSV 已导出: {paths['csv']}")
    else:
        print(render_summary(report))
        print()
        print(render_table(report, limit=args.table_limit))
        print()
        print("📁 输出文件:")
        for key, path in paths.items():
            print(f"   {key:14s} -> {path}")
    if report.warnings:
        # JSON 模式下 stdout 必须保持纯净，提示信息一律走 stderr
        stream = sys.stderr if args.format == "json" else sys.stdout
        print("\n⚠️  提示:", file=stream)
        for warning in report.warnings:
            print(f"   - {warning}", file=stream)
    return 0


def cmd_compare(args: argparse.Namespace) -> int:
    """对比两个关键词的结果报告。"""
    _setup_logging(args.verbose)
    left = SearchReport.from_dict(json.loads(Path(args.left).read_text(encoding="utf-8")))
    right = SearchReport.from_dict(json.loads(Path(args.right).read_text(encoding="utf-8")))
    print(f"对比：《{left.keyword}》 vs 《{right.keyword}》")
    print("─" * 72)
    for label, report in (("左", left), ("右", right)):
        stats = report.stats
        prices = [i.price for i in report.items]
        if not prices:
            print(f"{label}: 无数据")
            continue
        print(
            f"{label}: 商品 {stats.get('group_count', 0)} 款 | "
            f"均价 ¥{sum(prices)/len(prices):.2f} | 最低 ¥{min(prices):.2f} | "
            f"最高 ¥{max(prices):.2f} | 跨平台同款 {stats.get('cross_platform_groups', 0)} 款"
        )
    return 0


def cmd_trend(args: argparse.Namespace) -> int:
    """查看某个关键词的历史价格趋势。"""
    _setup_logging(args.verbose)
    slug = slugify(args.keyword)
    from .core.trend import load_history

    snapshots = load_history(args.keyword, slug)
    if not snapshots:
        print(f"暂无《{args.keyword}》的历史快照，请先执行 search 命令。")
        return 1
    print(f"《{args.keyword}》共 {len(snapshots)} 个历史快照:")
    for snapshot in snapshots[-args.days :]:
        records = snapshot.get("records", [])
        prices = [r["price"] for r in records]
        if prices:
            print(
                f"  {snapshot['date']}  均价 ¥{sum(prices)/len(prices):8.2f}  "
                f"最低 ¥{min(prices):8.2f}  最高 ¥{max(prices):8.2f}  ({len(prices)} 条)"
            )
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    """把已保存的 JSON 结果重新渲染成 HTML 报告。"""
    _setup_logging(args.verbose)
    from .html_report import render_html_report

    report = SearchReport.from_dict(json.loads(Path(args.input).read_text(encoding="utf-8")))
    out = Path(args.output) if args.output else OUTPUT_DIR / f"{slugify(report.keyword)}.html"
    render_html_report(report, out)
    print(f"HTML 报告已生成: {out}")
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    """启动演示网页服务。"""
    from .web.server import serve

    serve(host=args.host, port=args.port, open_browser=not args.no_browser)
    return 0


def cmd_demo(args: argparse.Namespace) -> int:
    """生成一份可直接查看的演示数据集（用于文档/网页初始化示例）。"""
    _setup_logging(args.verbose)
    cfg = FetchConfig(
        keyword=args.keyword,
        platforms=list(PLATFORM_ORDER),
        pages=1,
        limit=args.limit,
        offline=True,
        fallback=True,
        verbose=False,
    )
    report = build_report(cfg)
    outdir = Path(args.outdir) if args.outdir else OUTPUT_DIR / "demo"
    outdir.mkdir(parents=True, exist_ok=True)
    json_path = write_json(report, outdir / "sample_result.json")
    csv_path = write_csv(report, outdir / "sample_result.csv")
    print(f"演示数据已生成:\n  {json_path}\n  {csv_path}")
    return 0


# --------------------------------------------------------------------------- #
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ecoprice",
        description="电商商品价格自动化采集与对比工具（京东 / 淘宝 / 拼多多）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""示例:
  ecoprice search 无线耳机 --platforms jd,taobao,pdd
  ecoprice search 机械键盘 --offline --format json --outdir output
  ecoprice search 蓝牙耳机 --min-price 100 --max-price 500
  ecoprice demo --keyword 无线耳机
  ecoprice serve --port 8000
""",
    )
    parser.add_argument("--verbose", action="store_true", help="输出调试日志")
    sub = parser.add_subparsers(dest="command", required=True)

    p_search = sub.add_parser("search", help="按关键词采集并对比商品")
    p_search.add_argument("keyword", help="搜索关键词")
    p_search.add_argument("--platforms", default=",".join(PLATFORM_ORDER), help="平台列表，逗号分隔")
    p_search.add_argument("--pages", type=int, default=1, help="每个平台抓取页数")
    p_search.add_argument("--limit", type=int, default=20, help="每平台最大商品数")
    p_search.add_argument("--timeout", type=float, default=12.0, help="单请求超时(秒)")
    p_search.add_argument("--delay", type=float, default=1.2, help="请求间隔(秒)")
    p_search.add_argument("--retries", type=int, default=2, help="失败重试次数")
    p_search.add_argument("--offline", action="store_true", help="强制使用离线仿真数据")
    p_search.add_argument("--no-fallback", action="store_true", help="抓取失败时不降级，直接报错")
    p_search.add_argument("--min-price", type=float, default=None, help="最低价格过滤")
    p_search.add_argument("--max-price", type=float, default=None, help="最高价格过滤")
    p_search.add_argument("--sort", default="price", choices=["price", "sales", "value"], help="排序方式")
    p_search.add_argument("--history-days", type=int, default=30, help="趋势回溯天数")
    p_search.add_argument("--format", default="table", choices=["table", "json", "csv"], help="输出格式")
    p_search.add_argument("--outdir", default=None, help="输出目录")
    p_search.add_argument("--table-limit", type=int, default=20, help="终端表格显示条数")
    p_search.add_argument("--no-charts", action="store_true", help="不生成图表")
    p_search.add_argument("--weight-price", type=float, default=None, help="价格权重")
    p_search.add_argument("--weight-sales", type=float, default=None, help="销量权重")
    p_search.add_argument("--weight-rating", type=float, default=None, help="评分权重")
    p_search.set_defaults(func=cmd_search)

    p_compare = sub.add_parser("compare", help="对比两份结果 JSON")
    p_compare.add_argument("left")
    p_compare.add_argument("right")
    p_compare.set_defaults(func=cmd_compare)

    p_trend = sub.add_parser("trend", help="查看历史价格趋势")
    p_trend.add_argument("keyword")
    p_trend.add_argument("--days", type=int, default=30)
    p_trend.set_defaults(func=cmd_trend)

    p_report = sub.add_parser("report", help="生成 HTML 报告")
    p_report.add_argument("input", help="结果 JSON 文件")
    p_report.add_argument("--output", default=None)
    p_report.set_defaults(func=cmd_report)

    p_serve = sub.add_parser("serve", help="启动演示网页")
    p_serve.add_argument("--host", default="0.0.0.0")
    p_serve.add_argument("--port", type=int, default=8000)
    p_serve.add_argument("--no-browser", action="store_true")
    p_serve.set_defaults(func=cmd_serve)

    p_demo = sub.add_parser("demo", help="生成演示数据集")
    p_demo.add_argument("--keyword", default="无线耳机")
    p_demo.add_argument("--limit", type=int, default=20)
    p_demo.add_argument("--outdir", default=None)
    p_demo.set_defaults(func=cmd_demo)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except KeyboardInterrupt:
        print("\n已中断", file=sys.stderr)
        return 130
    except Exception as exc:  # noqa: BLE001 - CLI 顶层兜底
        print(f"错误: {exc}", file=sys.stderr)
        if getattr(args, "verbose", False):
            raise
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
