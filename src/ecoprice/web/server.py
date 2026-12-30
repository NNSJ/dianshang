"""演示网页服务（仅依赖标准库，无需 Flask）。

路由：
  GET  /                 -> 演示页面
  GET  /api/sample       -> 初始化示例（输入数据示例 + 对应结果示例）
  POST /api/search       -> 现场调用 CLI 脚本执行一次采集并返回 JSON 结果
  GET  /api/health       -> 健康检查
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from ..config import OUTPUT_DIR, PLATFORM_ORDER

STATIC_DIR = Path(__file__).parent / "static"
SAMPLE_FILE = STATIC_DIR / "sample_data.json"
PROJECT_ROOT = Path(__file__).resolve().parents[3]


def _cli_command(keyword: str, platforms: list[str], limit: int, offline: bool) -> list[str]:
    cmd = [
        sys.executable,
        "-m",
        "ecoprice",
        "search",
        keyword,
        "--platforms",
        ",".join(platforms),
        "--limit",
        str(limit),
        "--format",
        "json",
        "--no-charts",
        "--outdir",
        str(OUTPUT_DIR / "web_runs"),
    ]
    if offline:
        cmd.append("--offline")
    return cmd


def run_cli(keyword: str, platforms: list[str], limit: int, offline: bool) -> dict:
    """以子进程方式真实调用命令行脚本，返回解析后的报告。"""
    env = dict(os.environ)
    src_path = str(PROJECT_ROOT / "src")
    env["PYTHONPATH"] = src_path + os.pathsep + env.get("PYTHONPATH", "")
    env["PYTHONIOENCODING"] = "utf-8"

    cmd = _cli_command(keyword, platforms, limit, offline)
    proc = subprocess.run(
        cmd,
        cwd=str(PROJECT_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"脚本执行失败({proc.returncode}): {proc.stderr.strip()[:500]}")
    stdout = proc.stdout.strip()
    if not stdout:
        raise RuntimeError(f"脚本未返回任何内容: {proc.stderr.strip()[:300]}")
    try:
        return json.loads(stdout)
    except json.JSONDecodeError:
        # 容错：stdout 可能混入非 JSON 前缀，取首个 '{' 到末尾重新解析
        start = stdout.find("{")
        if start < 0:
            raise RuntimeError(f"脚本未返回 JSON: {stdout[:300]}")
        try:
            return json.loads(stdout[start:])
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"脚本返回内容不是合法 JSON: {exc}") from exc


def load_sample() -> dict:
    """读取初始化示例。"""
    if SAMPLE_FILE.exists():
        return json.loads(SAMPLE_FILE.read_text(encoding="utf-8"))
    return {"input_example": [], "result_example": {}}


class Handler(BaseHTTPRequestHandler):
    server_version = "ecoprice-demo/1.0"

    def log_message(self, fmt: str, *args) -> None:  # noqa: A003 - 静默默认日志
        if os.environ.get("ECOPRICE_WEB_VERBOSE"):
            super().log_message(fmt, *args)

    # ------------------------------------------------------------------ #
    def _send(self, code: int, body: bytes, content_type: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, payload: dict, code: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send(code, body, "application/json; charset=utf-8")

    # ------------------------------------------------------------------ #
    def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler 约定
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            self._serve_static("index.html", "text/html; charset=utf-8")
        elif path == "/api/sample":
            self._json(load_sample())
        elif path == "/api/health":
            self._json({"status": "ok", "platforms": PLATFORM_ORDER})
        elif path.startswith("/static/"):
            name = path[len("/static/") :]
            self._serve_static(name, _content_type(name))
        else:
            self._json({"error": "not found"}, 404)

    def do_POST(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler 约定
        path = urlparse(self.path).path
        if path != "/api/search":
            self._json({"error": "not found"}, 404)
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            payload = json.loads(self.rfile.read(length) or b"{}")
        except (ValueError, json.JSONDecodeError):
            self._json({"error": "请求体不是合法 JSON"}, 400)
            return

        keyword = (payload.get("keyword") or "").strip()
        if not keyword:
            self._json({"error": "关键词不能为空"}, 400)
            return
        platforms = payload.get("platforms") or list(PLATFORM_ORDER)
        platforms = [p for p in platforms if p in PLATFORM_ORDER] or list(PLATFORM_ORDER)
        limit = int(payload.get("limit") or 15)
        offline = bool(payload.get("offline", False))

        try:
            report = run_cli(keyword, platforms, limit, offline)
        except Exception as exc:  # noqa: BLE001
            self._json({"error": str(exc), "traceback": traceback.format_exc()[-1200:]}, 500)
            return
        self._json({"ok": True, "report": report})

    # ------------------------------------------------------------------ #
    def _serve_static(self, name: str, content_type: str) -> None:
        target = (STATIC_DIR / name).resolve()
        if not str(target).startswith(str(STATIC_DIR.resolve())) or not target.exists():
            self._json({"error": "not found"}, 404)
            return
        self._send(200, target.read_bytes(), content_type)


def _content_type(name: str) -> str:
    if name.endswith(".html"):
        return "text/html; charset=utf-8"
    if name.endswith(".css"):
        return "text/css; charset=utf-8"
    if name.endswith(".js"):
        return "application/javascript; charset=utf-8"
    if name.endswith(".json"):
        return "application/json; charset=utf-8"
    if name.endswith(".svg"):
        return "image/svg+xml"
    return "application/octet-stream"


def serve(host: str = "0.0.0.0", port: int = 8000, open_browser: bool = False) -> None:
    """启动演示网页服务。"""
    httpd = ThreadingHTTPServer((host, port), Handler)
    url = f"http://127.0.0.1:{port}/"
    print(f"ecoprice 演示网页已启动: {url}")
    print("按 Ctrl+C 停止")
    if open_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n服务已停止")
    finally:
        httpd.server_close()


if __name__ == "__main__":
    serve(open_browser=False)
