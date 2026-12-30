"""全局配置：平台元数据、评分权重、抓取节流参数。"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = PACKAGE_ROOT.parent.parent
DATA_DIR = Path(os.environ.get("ECOPRICE_DATA_DIR", PROJECT_ROOT / "data"))
OUTPUT_DIR = Path(os.environ.get("ECOPRICE_OUTPUT_DIR", PROJECT_ROOT / "output"))
HISTORY_DIR = DATA_DIR / "history"

PLATFORMS = {
    "jd": {
        "name": "京东",
        "color": "#e1251b",
        "search_url": "https://search.jd.com/Search?keyword={keyword}&enc=utf-8&page={page}",
        "referer": "https://www.jd.com/",
    },
    "taobao": {
        "name": "淘宝/天猫",
        "color": "#ff5000",
        "search_url": "https://s.taobao.com/search?q={keyword}&s=0",
        "referer": "https://www.taobao.com/",
    },
    "pdd": {
        "name": "拼多多",
        "color": "#e02e24",
        "search_url": "https://mobile.yangkeduo.com/proxy/api/search?keyword={keyword}&page={page}&size=20",
        "referer": "https://mobile.yangkeduo.com/",
    },
}

PLATFORM_ORDER = ["jd", "taobao", "pdd"]

DEFAULT_WEIGHTS = {
    "price": 0.50,
    "sales": 0.25,
    "rating": 0.25,
}


@dataclass
class FetchConfig:
    """一次采集任务的参数。"""

    keyword: str
    platforms: list[str] = field(default_factory=lambda: list(PLATFORM_ORDER))
    pages: int = 1
    limit: int = 20
    timeout: float = 12.0
    delay: float = 1.2
    retries: int = 2
    offline: bool = False
    fallback: bool = True
    weights: dict[str, float] = field(default_factory=lambda: dict(DEFAULT_WEIGHTS))
    min_price: float | None = None
    max_price: float | None = None
    sort: str = "price"
    with_trend: bool = True
    history_days: int = 30
    cookie: str | None = None
    verbose: bool = True

    @classmethod
    def from_env(cls, keyword: str, **kwargs) -> "FetchConfig":
        cookie = kwargs.pop("cookie", None) or os.environ.get("ECOPRICE_COOKIE")
        kwargs["cookie"] = cookie
        return cls(keyword=keyword, **kwargs)


@dataclass
class Settings:
    """运行时可调参数（权重、阈值等）。"""

    weights: dict[str, float] = field(default_factory=lambda: dict(DEFAULT_WEIGHTS))
    min_score_for_tag: float = 82.0
    high_rating: float = 4.8
    dedup_threshold: float = 0.62


SETTINGS = Settings()
