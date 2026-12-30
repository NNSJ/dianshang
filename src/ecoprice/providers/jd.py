"""京东搜索适配器：解析 search.jd.com 的 <li class="gl-item"> 结构。"""

from __future__ import annotations

import logging
import re
from typing import Any

from ..config import PLATFORMS
from ..models import Product
from .base import BaseProvider, register_provider
from .http_client import BlockedError

LOGGER = logging.getLogger("ecoprice.provider.jd")

PRICE_RE = re.compile(r"(\d+(?:\.\d+)?)")
TAG_RE = re.compile(r"<[^>]+>")


def _clean(text: str) -> str:
    return TAG_RE.sub("", text or "").replace("&nbsp;", " ").strip()


def _attr(fragment: str, attr: str) -> str:
    match = re.search(rf'{attr}="([^"]*)"', fragment)
    return match.group(1) if match else ""


@register_provider
class JDProvider(BaseProvider):
    key = "jd"
    display_name = PLATFORMS["jd"]["name"]

    def search(self, keyword: str, pages: int, limit: int) -> list[Product]:
        cfg = PLATFORMS["jd"]
        products: list[Product] = []
        for page in range(1, pages + 1):
            url = cfg["search_url"].format(keyword=keyword, page=page)
            resp = self.client.get(url, referer=cfg["referer"])
            html = resp.text
            if "gl-item" not in html:
                raise BlockedError("京东返回页面不含商品节点，判定为风控拦截")
            products.extend(self._parse(html, keyword))
            if len(products) >= limit:
                break
        return products[:limit]

    def _parse(self, html: str, keyword: str) -> list[Product]:
        results: list[Product] = []
        blocks = re.split(r'<li[^>]*class="gl-item"[^>]*>', html)[1:]
        for block in blocks:
            block = block.split("</li>", 1)[0]
            sku = _attr(block, "data-sku") or _attr(block, "data-spu")
            title = ""
            title_match = re.search(r'<div class="p-name[^"]*">(.*?)</div>', block, re.S)
            if title_match:
                title = _clean(title_match.group(1))
            if not title:
                continue
            price = 0.0
            price_match = re.search(r'<div class="p-price[^"]*">(.*?)</div>', block, re.S)
            if price_match:
                price_text = _clean(price_match.group(1))
                price_match2 = PRICE_RE.search(price_text)
                if price_match2:
                    price = float(price_match2.group(1))
            if not price:
                price_attr = _attr(block, "data-price")
                if price_attr:
                    price = float(price_attr)
            shop = ""
            shop_match = re.search(r'<div class="p-shop[^"]*">(.*?)</div>', block, re.S)
            if shop_match:
                shop = _clean(shop_match.group(1))
            sales = ""
            commit_match = re.search(r'<div class="p-commit[^"]*">(.*?)</div>', block, re.S)
            if commit_match:
                sales = _clean(commit_match.group(1))
            rating = 0.0
            rating_match = re.search(r'data-score="([\d.]+)"', block)
            if rating_match:
                rating = float(rating_match.group(1))
            image = ""
            img_match = re.search(r'<img[^>]+data-lazy-img="([^"]+)"', block)
            if not img_match:
                img_match = re.search(r'<img[^>]+src="([^"]+)"', block)
            if img_match:
                image = img_match.group(1)
            tags = re.findall(r'<i class="promo-([a-z]+)"', block)
            results.append(
                Product(
                    platform=self.key,
                    product_id=sku or f"jd-{abs(hash(title)) % 10**10}",
                    title=title,
                    url=f"https://item.jd.com/{sku}.html" if sku else "",
                    price=price,
                    sales=self._to_int(sales),
                    shop_name=shop,
                    shop_rating=rating,
                    review_count=self._to_int(sales),
                    image=image or None,
                    tags=tags,
                    source="live",
                    raw={"keyword": keyword},
                )
            )
        return results
