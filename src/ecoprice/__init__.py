"""ecoprice —— 电商商品价格自动化采集与对比工具。"""

__version__ = "1.0.0"

from .models import (
    CompareRow,
    Offer,
    Product,
    ProductGroup,
    RankedItem,
    SearchReport,
    TrendSummary,
)

__all__ = [
    "CompareRow",
    "Offer",
    "Product",
    "ProductGroup",
    "RankedItem",
    "SearchReport",
    "TrendSummary",
    "__version__",
]
