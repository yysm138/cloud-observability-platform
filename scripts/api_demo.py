#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
api_demo.py —— 通过真实 HTTP 调用演示 cloud-app 的业务接口、异常处理与自定义指标。
用法：python scripts/api_demo.py --base-url http://localhost:8000
（仅使用 Python 标准库，Windows / Linux 均可运行）
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request


def call(base: str, method: str, path: str, payload=None, expect=None):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(base.rstrip("/") + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            status, body = resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        status, body = exc.code, exc.read().decode("utf-8", "replace")
    ok = "OK" if (expect is None or status == expect) else "UNEXPECTED"
    preview = body.replace("\n", " ")[:180]
    print(f"[{ok}] {method:4s} {path:34s} -> HTTP {status}  {preview}")
    return status, body


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://localhost:8000")
    args = parser.parse_args()
    base = args.base_url

    steps = [
        ("GET", "/healthz", None, 200),
        ("POST", "/api/orders", {"item": "notebook", "quantity": 2}, 201),
        ("POST", "/api/orders", {"item": "mouse", "quantity": 1}, 201),
        ("POST", "/api/orders", {"item": "keyboard", "quantity": 3}, 201),
        ("POST", "/api/orders", {"item": "headset", "quantity": 1}, 201),
        ("POST", "/api/orders", {"item": "monitor", "quantity": 2}, 201),
        ("GET", "/api/orders", None, 200),
        ("GET", "/api/orders/1", None, 200),
        ("GET", "/api/slow?ms=120", None, 200),
        # 异常输入测试：不存在的订单 / 非法数量 / 非法延迟参数
        ("GET", "/api/orders/999999", None, 404),
        ("POST", "/api/orders", {"item": "bad", "quantity": 0}, 400),
        ("GET", "/api/slow?ms=abc", None, 400),
        ("GET", "/api/alerts", None, 200),
        ("GET", "/", None, 200),
        ("GET", "/metrics", None, 200),
    ]
    failures = 0
    for method, path, payload, expect in steps:
        status, _ = call(base, method, path, payload, expect)
        if status != expect:
            failures += 1
    print("RESULT:", "ALL PASSED" if failures == 0 else f"{failures} UNEXPECTED STATUS")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
