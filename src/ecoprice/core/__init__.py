"""核心处理流水线：清洗、去重、评分、趋势。"""

from .collector import build_report, collect
from .cleaner import clean_all, normalize_product
from .dedup import group_products
from .scoring import score_groups, tag_offers
from .trend import build_trends, save_history

__all__ = [
    "build_report",
    "collect",
    "clean_all",
    "normalize_product",
    "group_products",
    "score_groups",
    "tag_offers",
    "build_trends",
    "save_history",
]
