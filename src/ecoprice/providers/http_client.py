"""带重试、限速、随机 UA 与风控识别的 HTTP 客户端。"""

from __future__ import annotations

import logging
import random
import time
from typing import Any

import requests

LOGGER = logging.getLogger("ecoprice.http")

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:123.0) Gecko/20100101 Firefox/123.0",
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_2 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.2 Mobile/15E148 Safari/604.1",
]

# 命中这些特征即认为触发了风控/登录墙
BLOCK_MARKERS = (
    "请输入验证码",
    "验证一下",
    "访问受限",
    "当前人数过多",
    "login",
    "登录",
    "captcha",
    "anti_content",
    "风险",
    "滑动验证",
)


class BlockedError(RuntimeError):
    """平台返回风控页面或登录墙。"""


class HttpClient:
    """轻量 HTTP 客户端：自动重试 + 抖动间隔 + 风控检测。"""

    def __init__(
        self,
        timeout: float = 12.0,
        retries: int = 2,
        delay: float = 1.2,
        cookie: str | None = None,
        verbose: bool = True,
    ) -> None:
        self.timeout = timeout
        self.retries = retries
        self.delay = delay
        self.verbose = verbose
        self.session = requests.Session()
        self.session.headers.update(
            {
                "Accept": "application/json, text/plain, */*",
                "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
                "Connection": "keep-alive",
                "Cookie": cookie or "",
            }
        )
        self._last_request_at = 0.0

    # ------------------------------------------------------------------ #
    def _rotate_ua(self) -> None:
        self.session.headers["User-Agent"] = random.choice(USER_AGENTS)

    def _throttle(self) -> None:
        elapsed = time.time() - self._last_request_at
        wait = self.delay + random.uniform(0, 0.6) - elapsed
        if wait > 0:
            time.sleep(wait)
        self._last_request_at = time.time()

    def _detect_block(self, text: str) -> None:
        head = text[:4000]
        for marker in BLOCK_MARKERS:
            if marker in head:
                raise BlockedError(f"命中平台风控特征: {marker!r}")

    def get(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        referer: str | None = None,
        params: dict[str, Any] | None = None,
        check_block: bool = True,
    ) -> requests.Response:
        last_error: Exception | None = None
        for attempt in range(self.retries + 1):
            try:
                self._throttle()
                self._rotate_ua()
                merged = dict(self.session.headers)
                if referer:
                    merged["Referer"] = referer
                if headers:
                    merged.update(headers)
                resp = self.session.get(
                    url, headers=merged, params=params, timeout=self.timeout
                )
                if resp.status_code >= 500:
                    raise requests.HTTPError(f"HTTP {resp.status_code}")
                if check_block and resp.status_code == 200:
                    self._detect_block(resp.text[:4000])
                if self.verbose:
                    LOGGER.info("GET %s -> %s (%d bytes)", url, resp.status_code, len(resp.content))
                return resp
            except BlockedError:
                raise
            except Exception as exc:  # noqa: BLE001 - 网络异常统一重试
                last_error = exc
                if self.verbose:
                    LOGGER.warning("请求失败(%s/%s): %s", attempt + 1, self.retries + 1, exc)
                time.sleep(1.2 * (attempt + 1))
        raise RuntimeError(f"请求失败: {url} -> {last_error}")
