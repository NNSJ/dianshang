"""平台适配器集合（导入即完成注册）。"""

from .base import BaseProvider, ProviderRegistry, REGISTRY
from .http_client import BlockedError, HttpClient
from .jd import JDProvider
from .pdd import PDDProvider
from .simulator import simulate_products
from .taobao import TaobaoProvider

__all__ = [
    "BaseProvider",
    "BlockedError",
    "HttpClient",
    "JDProvider",
    "PDDProvider",
    "ProviderRegistry",
    "REGISTRY",
    "TaobaoProvider",
    "simulate_products",
]
