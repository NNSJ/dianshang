"""数据清洗：价格/销量/评分归一化，标题去噪。"""

from __future__ import annotations

import re
import unicodedata

from ..models import Product

# 长词在前：正则交替按最左优先匹配，复合短语必须排在单词之前
# "旗舰(?!版)"：旗舰版是有效规格名，只有裸"旗舰"才是营销词
PROMO_NOISE = re.compile(
    r"(正品包邮|百亿补贴|官方旗舰店|京东自营|天猫超市|新品上市|限时直降|满减赠送|全国联保|"
    r"正品|包邮|官方|旗舰(?!版)|现货|新品|热卖|爆款|直降|补贴|限时|秒杀|特价|赠品|"
    r"全新|国行|顺丰|闪电|自营|上市|旗舰店|活动|优惠|折扣|券后|含税|联保)"
)

PRICE_NOISE = re.compile(r"[￥¥$元\s,，]")
SALES_RE = re.compile(r"(\d+(?:\.\d+)?)\s*万\+?\s*(?:人)?(?:付款|评价|购买|销量)")
RATING_RE = re.compile(r"(\d(?:\.\d)?)\s*分")
RATING_CONTEXT_RE = re.compile(r"评分[:：\s]*(\d(?:\.\d)?)")


def normalize_text(text: str) -> str:
    """全角转半角 + 压缩空白。"""
    if not text:
        return ""
    text = unicodedata.normalize("NFKC", text)
    return re.sub(r"\s+", " ", text).strip()


def parse_price(value) -> float:
    """从任意价格表示中解析出浮点数，失败返回 0。"""
    if value is None:
        return 0.0
    if isinstance(value, (int, float)):
        return round(float(value), 2)
    text = PRICE_NOISE.sub("", normalize_text(str(value)))
    match = re.search(r"(\d+(?:\.\d+)?)", text)
    return round(float(match.group(1)), 2) if match else 0.0


def parse_sales(value) -> int:
    """解析销量文本，例如 '1.2万+ 人付款' -> 12000。"""
    if value is None:
        return 0
    if isinstance(value, (int, float)):
        return int(value)
    text = normalize_text(str(value))
    match = SALES_RE.search(text)
    if match:
        return int(float(match.group(1)) * 10000)
    digits = re.sub(r"[^\d]", "", text)
    return int(digits) if digits else 0


def parse_rating(value) -> float:
    """解析店铺评分文本，例如 '4.9分' / '店铺评分 4.5' -> 4.9 / 4.5。"""
    if value is None:
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    text = normalize_text(str(value))
    match = RATING_RE.search(text) or RATING_CONTEXT_RE.search(text)
    return float(match.group(1)) if match else 0.0


def clean_title(title: str) -> str:
    """去除营销词与括号噪声，保留品牌与型号核心信息。"""
    text = normalize_text(title)
    text = re.sub(r"[【】\[\]（）()]+", " ", text)
    text = PROMO_NOISE.sub(" ", text)
    return re.sub(r"\s+", " ", text).strip()


def normalize_product(product: Product) -> Product | None:
    """就地清洗一条商品记录；关键字段缺失则返回 None。"""
    product.title = normalize_text(product.title)
    if not product.title:
        return None
    product.clean_title = clean_title(product.title) or product.title
    product.price = parse_price(product.price)
    if product.price <= 0:
        return None
    product.original_price = parse_price(product.original_price) if product.original_price else None
    if product.original_price and product.original_price < product.price:
        product.original_price = None
    product.sales = parse_sales(product.sales)
    product.shop_name = normalize_text(product.shop_name)
    product.shop_rating = parse_rating(product.shop_rating)
    product.review_count = parse_sales(product.review_count)
    if product.shop_rating <= 0:
        # 无评分时用销量口碑反推一个可信区间，避免 0 分污染排名
        product.shop_rating = round(min(5.0, 4.3 + min(0.6, product.sales / 200000)), 1)
    return product


def clean_all(products: list[Product]) -> tuple[list[Product], list[str]]:
    """批量清洗，返回 (有效商品, 丢弃原因列表)。"""
    cleaned: list[Product] = []
    dropped: list[str] = []
    for product in products:
        result = normalize_product(product)
        if result is None:
            dropped.append(product.title or "<空标题>")
        else:
            cleaned.append(result)
    return cleaned, dropped
