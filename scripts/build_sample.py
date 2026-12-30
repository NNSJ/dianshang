"""生成演示网页初始化所需的示例数据（输入示例 + 对应结果示例）。"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ecoprice.config import PLATFORM_ORDER, FetchConfig  # noqa: E402
from ecoprice.core.collector import build_report  # noqa: E402

SAMPLE_KEYWORD = "无线耳机"
STATIC_DIR = ROOT / "src" / "ecoprice" / "web" / "static"


def main() -> int:
    cfg = FetchConfig(
        keyword=SAMPLE_KEYWORD,
        platforms=list(PLATFORM_ORDER),
        pages=1,
        limit=18,
        offline=True,
        fallback=True,
        verbose=False,
    )
    report = build_report(cfg)

    raw = report.stages.get("raw", [])
    # 输入示例按平台轮转取样，保证示例覆盖三个平台
    by_platform: dict[str, list] = {}
    for row in raw:
        by_platform.setdefault(row["platform"], []).append(row)
    interleaved: list = []
    index = 0
    while len(interleaved) < 9:
        added = False
        for platform in PLATFORM_ORDER:
            bucket = by_platform.get(platform, [])
            if index < len(bucket):
                interleaved.append(bucket[index])
                added = True
        if not added:
            break
        index += 1

    # 优先纳入带营销噪声的记录，让示例直观展示"清洗"这一步的效果
    noisy = [r for r in interleaved if r["title"] != r["clean_title"]]
    if noisy:
        keep = noisy[:2]
        rest = [r for r in interleaved if r not in keep]
        interleaved = keep + rest
    else:
        noisy = [r for r in raw if r["title"] != r["clean_title"]]
        if noisy:
            interleaved = noisy[:2] + interleaved[:7]

    result = report.to_dict()
    # 结果示例裁剪到 8 条，便于页面展示
    result["items"] = result["items"][:8]

    payload = {
        "keyword": SAMPLE_KEYWORD,
        "input_example": interleaved[:9],
        "result_example": result,
    }
    STATIC_DIR.mkdir(parents=True, exist_ok=True)
    out = STATIC_DIR / "sample_data.json"
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"已生成 {out} ({out.stat().st_size} 字节)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
