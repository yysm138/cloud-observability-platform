#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
loadgen —— 课程设计自带的轻量压测工具（纯 Python 标准库）

两种模式：
  cpu  : 启动多个纯 CPU 忙循环子进程，模拟高负载，用于验证 CPU 曲线、阈值线与告警触发/恢复；
  http : 多线程 HTTP 压测，用于给 cloud-app 制造真实请求，验证 QPS、延迟和订单类业务指标变化。

运行示例（在 cloud-monitoring 目录下）：
  docker compose --profile testing run --rm loadgen cpu --workers 4 --duration 120
  docker compose --profile testing run --rm loadgen http --url "http://cloud-app:8000/api/slow?ms=50" --concurrency 8 --duration 60
"""
from __future__ import annotations

import argparse
import json
import multiprocessing
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def log(level: str, event: str, **fields) -> None:
    tail = " ".join(f"{k}={json.dumps(v, ensure_ascii=False) if isinstance(v, str) and (' ' in v or '=' in v) else v}" for k, v in fields.items())
    print(f"{now()} level={level} event={event} {tail}", flush=True)


def _burn(stop: multiprocessing.Event) -> None:
    """纯 Python 整数运算忙循环，确保占满一个 CPU 核。"""
    x = 123456789
    while not stop.is_set():
        for _ in range(200000):
            x = (x * 1103515245 + 12345) & 0x7FFFFFFF


def run_cpu(args: argparse.Namespace) -> int:
    workers = max(1, min(args.workers, 64))
    duration = max(1, args.duration)
    log("INFO", "loadgen_start", mode="cpu", workers=workers, duration_s=duration, host=os.uname().nodename)
    stop = multiprocessing.Event()
    procs = []
    for _ in range(workers):
        p = multiprocessing.Process(target=_burn, args=(stop,), daemon=True)
        p.start()
        procs.append(p)
    started = time.time()
    try:
        while time.time() - started < duration:
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        for p in procs:
            p.join(timeout=3)
            if p.is_alive():
                p.terminate()
    elapsed = round(time.time() - started, 2)
    summary = {"mode": "cpu", "workers": workers, "duration_s": elapsed, "status": "completed"}
    log("INFO", "loadgen_finish", **summary)
    print("SUMMARY " + json.dumps(summary, ensure_ascii=False), flush=True)
    return 0


def _http_worker(url: str, timeout: float, stop: threading.Event, results: list, lock: threading.Lock) -> None:
    local = []
    while not stop.is_set():
        started = time.perf_counter()
        status = 0
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "cloud-observability-loadgen/1.0"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                resp.read()
                status = resp.status
        except urllib.error.HTTPError as exc:
            status = exc.code
            try:
                exc.read()
            except Exception:
                pass
        except Exception:
            status = 0
        elapsed = time.perf_counter() - started
        local.append((status, elapsed))
    with lock:
        results.extend(local)


def _percentile(sorted_values: list, pct: float) -> float:
    if not sorted_values:
        return 0.0
    index = min(len(sorted_values) - 1, max(0, int(round((pct / 100.0) * (len(sorted_values) - 1)))))
    return sorted_values[index]


def run_http(args: argparse.Namespace) -> int:
    concurrency = max(1, min(args.concurrency, 256))
    duration = max(1, args.duration)
    log("INFO", "loadgen_start", mode="http", url=args.url, concurrency=concurrency, duration_s=duration)
    stop = threading.Event()
    results: list = []
    lock = threading.Lock()
    threads = [threading.Thread(target=_http_worker, args=(args.url, args.timeout, stop, results, lock), daemon=True) for _ in range(concurrency)]
    started = time.perf_counter()
    for thread in threads:
        thread.start()
    try:
        while time.perf_counter() - started < duration:
            time.sleep(0.2)
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        for thread in threads:
            thread.join(timeout=args.timeout + 2)
    elapsed = time.perf_counter() - started
    latencies = sorted(item[1] for item in results)
    statuses: dict = {}
    for status, _ in results:
        key = str(status)
        statuses[key] = statuses.get(key, 0) + 1
    total = len(results)
    success = sum(1 for status, _ in results if 200 <= status < 400)
    summary = {
        "mode": "http",
        "url": args.url,
        "concurrency": concurrency,
        "duration_s": round(elapsed, 2),
        "total_requests": total,
        "success_requests": success,
        "error_requests": total - success,
        "throughput_rps": round(total / elapsed, 2) if elapsed > 0 else 0.0,
        "avg_ms": round((sum(latencies) / total) * 1000, 2) if total else 0.0,
        "p50_ms": round(_percentile(latencies, 50) * 1000, 2),
        "p95_ms": round(_percentile(latencies, 95) * 1000, 2),
        "p99_ms": round(_percentile(latencies, 99) * 1000, 2),
        "status_counts": statuses,
    }
    log("INFO", "loadgen_finish", mode="http", total=total, throughput_rps=summary["throughput_rps"])
    print("SUMMARY " + json.dumps(summary, ensure_ascii=False), flush=True)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Cloud observability project load generator")
    sub = parser.add_subparsers(dest="mode", required=True)

    cpu = sub.add_parser("cpu", help="CPU stress mode")
    cpu.add_argument("--workers", type=int, default=4)
    cpu.add_argument("--duration", type=int, default=120)
    cpu.set_defaults(func=run_cpu)

    http = sub.add_parser("http", help="HTTP load mode")
    http.add_argument("--url", required=True)
    http.add_argument("--concurrency", type=int, default=8)
    http.add_argument("--duration", type=int, default=60)
    http.add_argument("--timeout", type=float, default=10.0)
    http.set_defaults(func=run_http)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
