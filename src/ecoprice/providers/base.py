"""采集适配器基类与注册表。"""

from __future__ import annotations

import abc
import logging

from ..models import Product
from .http_client import BlockedError, HttpClient

LOGGER = logging.getLogger("ecoprice.provider")


class BaseProvider(abc.ABC):
    """所有平台适配器的统一接口。"""

    key: str = "base"
    display_name: str = "base"

    def __init__(self, client: HttpClient) -> None:
        self.client = client

    @abc.abstractmethod
    def search(self, keyword: str, pages: int, limit: int) -> list[Product]:
        """按关键词抓取商品列表。"""

    def __enter__(self) -> "BaseProvider":
        return self

    def __exit__(self, *exc_info) -> None:
        self.client.session.close()

    @staticmethod
    def _to_int(text: str | None) -> int:
        """从 '1.2万+ 人评价' 之类文本中抽取销量/评价数。"""
        if not text:
            return 0
        text = text.replace(",", "").replace("+", "").strip()
        try:
            if "万" in text:
                return int(float(text.replace("万", "").strip()) * 10000)
            if "亿" in text:
                return int(float(text.replace("亿", "").strip()) * 100000000)
            digits = "".join(ch for ch in text if ch.isdigit())
            return int(digits) if digits else 0
        except ValueError:
            return 0


class ProviderRegistry:
    """按 key 注册/获取适配器。"""

    def __init__(self) -> None:
        self._providers: dict[str, type[BaseProvider]] = {}

    def register(self, provider_cls: type[BaseProvider]) -> type[BaseProvider]:
        self._providers[provider_cls.key] = provider_cls
        return provider_cls

    def get(self, key: str, client: HttpClient) -> BaseProvider:
        if key not in self._providers:
            raise KeyError(f"未知平台适配器: {key}")
        return self._providers[key](client)

    def keys(self) -> list[str]:
        return list(self._providers)


REGISTRY = ProviderRegistry()


def register_provider(cls: type[BaseProvider]) -> type[BaseProvider]:
    return REGISTRY.register(cls)


__all__ = [
    "BaseProvider",
    "BlockedError",
    "ProviderRegistry",
    "REGISTRY",
    "register_provider",
]
