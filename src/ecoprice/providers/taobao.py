"""淘宝/天猫搜索适配器：解析 s.taobao.com 的商品卡片列表。"""

from __future__ import annotations

import logging
import re

from ..config import PLATFORMS
from ..models import Product
from .base import BaseProvider, register_provider
from .http_client import BlockedError

LOGGER = logging.getLogger("ecoprice.provider.taobao")

TAG_RE = re.compile(r"<[^>]+>")
NUM_RE = re.compile(r"(\d+(?:\.\d+)?)")


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", TAG_RE.sub("", text or "")).strip()


@register_provider
class TaobaoProvider(BaseProvider):
    key = "taobao"
    display_name = PLATFORMS["taobao"]["name"]

    def search(self, keyword: str, pages: int, limit: int) -> list[Product]:
        cfg = PLATFORMS["taobao"]
        products: list[Product] = []
        for page in range(1, pages + 1):
            url = cfg["search_url"].format(keyword=keyword)
            params = {"q": keyword, "s": (page - 1) * 44} if page > 1 else None
            resp = self.client.get(url, referer=cfg["referer"], params=params)
            html = resp.text
            if "g_page_config" not in html and "items" not in html:
                raise BlockedError("淘宝返回页面无商品配置数据，判定为登录墙/风控")
            products.extend(self._parse(html, keyword))
            if len(products) >= limit:
                break
        return products[:limit]

    def _parse(self, html: str, keyword: str) -> list[Product]:
        results: list[Product] = []
        blocks = re.split(r'<div class="(?:Card--doubleCardWrapper|[a-zA-Z0-9_-]*[Ii]tem[^"]*)"', html)[1:]
        for block in blocks:
            block = block.split("</div></div>", 1)[0]
            title_match = re.search(r'<div class="[^\"]*title[^\"]*"[^>]*>(.*?)</div>', block, re.S)
            if not title_match:
                title_match = re.search(r'<a[^>]+title="([^"]+)"', block)
            title = _clean(title_match.group(1)) if title_match else ""
            if not title:
                continue
            price = 0.0
            price_match = re.search(r'<div class="[^\"]*price[^\"]*"[^>]*>(.*?)</div>', block, re.S)
            if price_match:
                num = NUM_RE.search(_clean(price_match.group(1)))
                if num:
                    price = float(num.group(1))
            sales_text = ""
            sales_match = re.search(r'<div class="[^\"]*(?:sales|realSales)[^\"]*"[^>]*>(.*?)</div>', block, re.S)
            if sales_match:
                sales_text = _clean(sales_match.group(1))
            shop = ""
            shop_match = re.search(r'<a[^>]*class="[^"]*shop[^"]*"[^>]*>(.*?)</a>', block, re.S)
            if shop_match:
                shop = _clean(shop_match.group(1))
            rating = 0.0
            rating_match = re.search(r'([\d.]+)\s*分', block)
            if rating_match:
                rating = float(rating_match.group(1))
            item_id = ""
            id_match = re.search(r'itemId["\':= ]+(\d+)', block) or re.search(r'/item/(\d+)', block)
            if id_match:
                item_id = id_match.group(1)
            results.append(
                Product(
                    platform=self.key,
                    product_id=item_id or f"tb-{abs(hash(title)) % 10**10}",
                    title=title,
                    url=f"https://item.taobao.com/item.htm?id={item_id}" if item_id else "",
                    price=price,
                    sales=self._to_int(sales_text),
                    shop_name=shop,
                    shop_rating=rating,
                    review_count=self._to_int(sales_text),
                    source="live",
                    raw={"keyword": keyword},
                )
            )
        return results
