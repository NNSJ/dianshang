"""拼多多适配器：优先走移动端 proxy API，失败时回落到 SSR 页面解析。"""

from __future__ import annotations

import json
import logging
import re

from ..config import PLATFORMS
from ..models import Product
from .base import BaseProvider, register_provider
from .http_client import BlockedError

LOGGER = logging.getLogger("ecoprice.provider.pdd")

JSON_RE = re.compile(r"window\.rawData\s*=\s*(\{.*?\});", re.S)
SCRIPT_JSON_RE = re.compile(r"<script[^>]*>(.*?)</script>", re.S)
TAG_RE = re.compile(r"<[^>]+>")


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", TAG_RE.sub("", text or "")).strip()


@register_provider
class PDDProvider(BaseProvider):
    key = "pdd"
    display_name = PLATFORMS["pdd"]["name"]

    def search(self, keyword: str, pages: int, limit: int) -> list[Product]:
        cfg = PLATFORMS["pdd"]
        try:
            return self._search_api(keyword, pages, limit)
        except Exception as exc:  # noqa: BLE001 - API 被风控时回落到页面解析
            LOGGER.info("拼多多 API 不可用(%s)，尝试页面解析", exc)
        return self._search_page(keyword, limit)

    def _search_api(self, keyword: str, pages: int, limit: int) -> list[Product]:
        cfg = PLATFORMS["pdd"]
        products: list[Product] = []
        for page in range(1, pages + 1):
            url = cfg["search_url"].format(keyword=keyword, page=page)
            resp = self.client.get(url, referer=cfg["referer"])
            try:
                payload = resp.json()
            except Exception as exc:  # noqa: BLE001
                raise BlockedError(f"拼多多返回非 JSON: {exc}") from exc
            if payload.get("error_code"):
                raise BlockedError(f"拼多多接口错误: {payload.get('error_code')}")
            items = payload.get("items") or payload.get("goods_list") or []
            for item in items:
                products.append(self._from_api(item, keyword))
            if len(products) >= limit:
                break
        if not products:
            raise BlockedError("拼多多接口返回空列表")
        return products[:limit]

    def _from_api(self, item: dict, keyword: str) -> Product:
        goods = item.get("item_data", item)
        price = float(
            goods.get("min_group_price")
            or goods.get("min_on_sale_group_price")
            or goods.get("price")
            or 0
        ) / 100
        sales = self._to_int(
            str(goods.get("sales_tip") or goods.get("sales") or goods.get("quantity") or "")
        )
        mall = goods.get("mall_name") or goods.get("mall") or ""
        rating = 0.0
        comment = goods.get("goods_comment_count") or goods.get("comment_count")
        if comment:
            try:
                rating = round(min(5.0, 4.0 + min(1.0, float(comment) / 100000)), 2)
            except (TypeError, ValueError):
                rating = 0.0
        goods_id = str(goods.get("goods_id") or goods.get("goods_sign") or "")
        return Product(
            platform=self.key,
            product_id=goods_id or f"pdd-{abs(hash(goods.get('goods_name', ''))) % 10**10}",
            title=goods.get("goods_name") or goods.get("goods_desc") or "",
            url=f"https://mobile.yangkeduo.com/goods.html?goods_id={goods_id}" if goods_id else "",
            price=price,
            sales=sales,
            shop_name=mall,
            shop_rating=rating,
            review_count=self._to_int(str(comment or "")),
            image=goods.get("hd_thumb_url") or goods.get("thumb_url"),
            tags=goods.get("category_name") and [goods["category_name"]] or [],
            source="live",
            raw={"keyword": keyword},
        )

    def _search_page(self, keyword: str, limit: int) -> list[Product]:
        url = f"https://mobile.yangkeduo.com/search_result.html?search_key={keyword}"
        resp = self.client.get(url, referer=PLATFORMS["pdd"]["referer"])
        html = resp.text
        match = JSON_RE.search(html)
        if not match:
            for script in SCRIPT_JSON_RE.findall(html):
                if "goods_name" in script and "goods_id" in script:
                    match = type("M", (), {"group": lambda self, i: script})()
                    break
        if not match:
            raise BlockedError("拼多多页面未找到商品数据（可能触发风控）")
        raw = match.group(1)
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise BlockedError(f"拼多多页面 JSON 解析失败: {exc}") from exc
        items = payload.get("items") or payload.get("goods") or []
        return [self._from_api(i, keyword) for i in items][:limit]
