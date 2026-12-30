"""去重与同款聚类：把不同平台的同款商品聚合到同一个 ProductGroup。"""

from __future__ import annotations

import re
from difflib import SequenceMatcher

from ..models import Offer, Product, ProductGroup

BRACKET_RE = re.compile(r"[【】\[\]（）()]+")
UNIT_RE = re.compile(r"\s+")
MODEL_RE = re.compile(r"([A-Za-z]+)\s*([0-9]+[A-Za-z]*\d*)")


def _normalize_key(title: str) -> str:
    """提取用于同款判定的核心 token。"""
    text = BRACKET_RE.sub(" ", title or "")
    text = re.sub(r"[\s\-_/·、,，]+", " ", text)
    text = re.sub(r"[（(【\[][^)）】\]]*[)）】\]]", "", text)
    return UNIT_RE.sub(" ", text).strip().lower()


def _tokens(title: str) -> set[str]:
    """中文按字 + 英文数字按词切分，作为相似度比较的 token 集合。"""
    text = _normalize_key(title)
    tokens: set[str] = set()
    for chunk in text.split():
        if re.fullmatch(r"[A-Za-z0-9]+", chunk):
            tokens.add(chunk)
        else:
            tokens.update(list(chunk))
    return tokens


def similarity(a: str, b: str) -> float:
    """综合 token Jaccard 与序列相似度，取较大值。"""
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return 0.0
    inter = len(ta & tb)
    jaccard = inter / len(ta | tb)
    seq = SequenceMatcher(None, _normalize_key(a), _normalize_key(b)).ratio()
    return max(jaccard, seq * 0.92)


def _model_signature(title: str) -> str:
    match = MODEL_RE.search(title or "")
    return match.group(0).replace(" ", "").lower() if match else ""


def group_products(products: list[Product], threshold: float = 0.62) -> list[ProductGroup]:
    """把商品聚成同款簇。

    判定顺序：
      1. 型号签名（字母+数字组合）完全一致 -> 直接同款
      2. 标题相似度 >= threshold -> 同款
    簇内以最低价作为代表报价，其余作为对比报价保留。
    """
    groups: list[ProductGroup] = []
    model_index: dict[str, int] = {}

    for product in sorted(products, key=lambda p: p.price):
        display_title = _title_of(product)
        signature = _model_signature(display_title)
        target_idx: int | None = None

        if signature and signature in model_index:
            target_idx = model_index[signature]
        else:
            for idx, group in enumerate(groups):
                if similarity(display_title, group.title) >= threshold:
                    target_idx = idx
                    break

        offer = Offer(
            platform=product.platform,
            product_id=product.product_id,
            title=display_title,
            url=product.url,
            price=product.price,
            sales=product.sales,
            shop_name=product.shop_name,
            shop_rating=product.shop_rating,
            review_count=product.review_count,
            image=product.image,
            source=product.source,
            tags=list(product.tags),
            clean_title=display_title,
        )

        if target_idx is None:
            group = ProductGroup(key=_group_key(product), title=display_title, offers=[offer])
            groups.append(group)
            if signature:
                model_index[signature] = len(groups) - 1
        else:
            groups[target_idx].offers.append(offer)

    for group in groups:
        group.offers.sort(key=lambda o: o.price)
    return groups


def _group_key(product: Product) -> str:
    import hashlib

    base = _normalize_key(_title_of(product)) or product.product_id
    return hashlib.md5(base.encode("utf-8")).hexdigest()[:10]


def _title_of(product: Product) -> str:
    """优先使用清洗后的标题，缺失时回退到原始标题。"""
    return product.clean_title or product.title
