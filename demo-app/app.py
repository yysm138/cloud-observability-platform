#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
cloud-app —— 云上订单演示服务（课程设计选题三的创新点载体）

它同时承担三件事：
1. 一个最小可用的业务服务：创建订单、查询订单、模拟慢请求、健康检查；
2. 自定义指标 exporter：在 /metrics 暴露请求量、延迟直方图、订单数等业务指标，
   由 Prometheus 的 cloud-app 抓取任务采集；
3. 告警通知接收端：接收 Alertmanager Webhook 推送的 firing / resolved 事件，
   写入 SQLite 的 alert_events 表，并在首页展示，形成“告警触发 -> 通知 -> 恢复”闭环。

仅使用 Python 3.11 标准库，无第三方依赖。
"""
from __future__ import annotations

import html
import json
import os
import re
import sqlite3
import sys
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

APP_VERSION = os.environ.get("APP_VERSION", "1.0.0")
SERVICE_NAME = "cloud-order-demo"
DB_PATH = os.environ.get("DB_PATH", "/app/data/orders.db")
PORT = int(os.environ.get("PORT", "8000"))
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SCHEMA_PATH = os.path.join(BASE_DIR, "schema.sql")

HISTOGRAM_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def log_event(level: str, event: str, **fields) -> None:
    """结构化日志输出到 stdout，由 Docker 日志驱动收集后再经 Promtail 推给 Loki。"""
    parts = [utc_now(), f"level={level}", f"event={event}"]
    for key, value in fields.items():
        text = str(value).replace("\r", " ").replace("\n", "\\n")
        if any(ch.isspace() or ch in '"=' for ch in text):
            text = json.dumps(text, ensure_ascii=False)
        parts.append(f"{key}={text}")
    print(" ".join(parts), flush=True)


# --------------------------------------------------------------------------- #
# SQLite 数据访问
# --------------------------------------------------------------------------- #
def db_connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    directory = os.path.dirname(os.path.abspath(DB_PATH))
    os.makedirs(directory, exist_ok=True)
    with open(SCHEMA_PATH, "r", encoding="utf-8") as fh:
        schema_sql = fh.read()
    conn = db_connect()
    try:
        conn.executescript(schema_sql)
        conn.commit()
    finally:
        conn.close()


def db_count(table: str) -> int:
    if table not in ("orders", "alert_events"):
        raise ValueError("unexpected table")
    conn = db_connect()
    try:
        row = conn.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()
        return int(row["n"])
    finally:
        conn.close()


# --------------------------------------------------------------------------- #
# 自定义指标注册表（纯标准库实现 Prometheus 文本格式）
# --------------------------------------------------------------------------- #
class MetricsRegistry:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.inflight = 0
        self.request_counts: dict[tuple[str, str, str], int] = {}
        self.histogram_counts = {b: 0 for b in HISTOGRAM_BUCKETS}
        self.histogram_inf = 0
        self.histogram_sum = 0.0
        self.histogram_count = 0
        self.orders_created = 0
        self.alert_notifications: dict[tuple[str, str], int] = {}

    def request_started(self) -> None:
        with self._lock:
            self.inflight += 1

    def observe_request(self, method: str, route: str, status: int, seconds: float) -> None:
        with self._lock:
            self.inflight = max(0, self.inflight - 1)
            if route in ("/metrics", "/healthz"):
                return  # 不把监控抓取与容器健康探针算作业务请求，避免污染 QPS 与延迟曲线
            key = (method, route, str(status))
            self.request_counts[key] = self.request_counts.get(key, 0) + 1
            self.histogram_sum += seconds
            self.histogram_count += 1
            self.histogram_inf += 1
            for bound in HISTOGRAM_BUCKETS:
                if seconds <= bound:
                    self.histogram_counts[bound] += 1

    def observe_order_created(self) -> None:
        with self._lock:
            self.orders_created += 1

    def observe_alert(self, alertname: str, status: str) -> None:
        with self._lock:
            key = (alertname, status)
            self.alert_notifications[key] = self.alert_notifications.get(key, 0) + 1

    def render(self) -> str:
        with self._lock:
            request_items = sorted(self.request_counts.items())
            alert_items = sorted(self.alert_notifications.items())
            lines: list[str] = []

            lines += [
                "# HELP app_info Application build information.",
                "# TYPE app_info gauge",
                f'app_info{{service="{SERVICE_NAME}",version="{APP_VERSION}"}} 1',
            ]

            lines += [
                "# HELP app_inflight_requests In-flight HTTP requests.",
                "# TYPE app_inflight_requests gauge",
                f"app_inflight_requests {self.inflight}",
            ]

            lines += [
                "# HELP app_requests_total Total HTTP requests handled by the demo application.",
                "# TYPE app_requests_total counter",
            ]
            for (method, route, status), value in request_items:
                lines.append(
                    f'app_requests_total{{method="{_esc(method)}",path="{_esc(route)}",status="{_esc(status)}"}} {value}'
                )

            lines += [
                "# HELP app_request_duration_seconds HTTP request duration in seconds.",
                "# TYPE app_request_duration_seconds histogram",
            ]
            for bound in HISTOGRAM_BUCKETS:
                lines.append(
                    f'app_request_duration_seconds_bucket{{le="{bound}"}} {self.histogram_counts[bound]}'
                )
            lines.append(f'app_request_duration_seconds_bucket{{le="+Inf"}} {self.histogram_inf}')
            lines.append(f"app_request_duration_seconds_sum {self.histogram_sum:.9f}")
            lines.append(f"app_request_duration_seconds_count {self.histogram_count}")

            lines += [
                "# HELP app_orders_created_total Orders created since this process started.",
                "# TYPE app_orders_created_total counter",
                f"app_orders_created_total {self.orders_created}",
            ]

            lines += [
                "# HELP app_alert_notifications_total Alertmanager webhook notifications received.",
                "# TYPE app_alert_notifications_total counter",
            ]
            for (alertname, status), value in alert_items:
                lines.append(
                    f'app_alert_notifications_total{{alertname="{_esc(alertname)}",status="{_esc(status)}"}} {value}'
                )

            lines += [
                "# HELP app_db_orders_count Number of orders persisted in SQLite.",
                "# TYPE app_db_orders_count gauge",
            ]
            try:
                lines.append(f"app_db_orders_count {db_count('orders')}")
            except Exception as exc:  # pragma: no cover - only on unexpected DB failure
                log_event("ERROR", "metrics_db_count_failed", table="orders", error=repr(exc))
                lines.append("app_db_orders_count 0")

            lines += [
                "# HELP app_alert_events_count Number of alert notifications persisted in SQLite.",
                "# TYPE app_alert_events_count gauge",
            ]
            try:
                lines.append(f"app_alert_events_count {db_count('alert_events')}")
            except Exception as exc:  # pragma: no cover
                log_event("ERROR", "metrics_db_count_failed", table="alert_events", error=repr(exc))
                lines.append("app_alert_events_count 0")

            return "\n".join(lines) + "\n"


def _esc(value: str) -> str:
    return str(value).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


METRICS = MetricsRegistry()


# --------------------------------------------------------------------------- #
# HTTP 层
# --------------------------------------------------------------------------- #
def normalize_route(path: str) -> str:
    if path in (
        "/",
        "/healthz",
        "/metrics",
        "/api/orders",
        "/api/slow",
        "/api/alerts",
        "/webhook/alertmanager",
    ):
        return path
    if re.fullmatch(r"/api/orders/\d+", path):
        return "/api/orders/:id"
    return "/other"


def _order_row(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "item": row["item"],
        "quantity": row["quantity"],
        "created_at": row["created_at"],
    }


def _alert_row(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "received_at": row["received_at"],
        "alertname": row["alertname"],
        "status": row["status"],
        "severity": row["severity"],
        "summary": row["summary"],
    }


class Handler(BaseHTTPRequestHandler):
    server_version = "cloud-app/" + APP_VERSION
    protocol_version = "HTTP/1.1"

    # ---- 基础设施 ---------------------------------------------------------
    def log_message(self, fmt, *args):  # 关闭 http.server 默认的 stderr 访问日志
        return

    def _begin(self, method: str) -> None:
        self._method = method
        self._start = time.perf_counter()
        parsed = urlparse(self.path)
        self._parsed_path = parsed.path
        self._query = parse_qs(parsed.query)
        self._route = normalize_route(parsed.path)
        if self._route not in ("/metrics", "/healthz"):
            METRICS.request_started()

    def _respond(self, status: int, payload, content_type: str = "application/json; charset=utf-8") -> None:
        if isinstance(payload, (dict, list)):
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        elif isinstance(payload, str):
            body = payload.encode("utf-8")
        else:
            body = payload
        elapsed = time.perf_counter() - self._start
        if self._route not in ("/metrics", "/healthz"):
            METRICS.observe_request(self._method, self._route, status, elapsed)
        try:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if self._method != "HEAD":
                self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _read_json(self):
        try:
            length = int(self.headers.get("Content-Length", "0") or "0")
        except ValueError:
            return None, "invalid_content_length"
        if length <= 0:
            return None, "empty_body"
        if length > 65536:
            return None, "body_too_large"
        raw = self.rfile.read(length)
        try:
            return json.loads(raw.decode("utf-8")), None
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            return None, f"invalid_json:{type(exc).__name__}"

    # ---- GET --------------------------------------------------------------
    def do_GET(self):
        self._begin("GET")
        path = self._parsed_path
        try:
            if path == "/":
                self._page_home()
            elif path == "/healthz":
                self._respond(200, {"status": "ok", "service": SERVICE_NAME, "version": APP_VERSION})
            elif path == "/metrics":
                self._respond(200, METRICS.render(), "text/plain; version=0.0.4; charset=utf-8")
            elif path == "/api/orders":
                self._list_orders()
            elif path.startswith("/api/orders/"):
                self._get_order(path)
            elif path == "/api/slow":
                self._slow_request()
            elif path == "/api/alerts":
                self._list_alerts()
            else:
                self._respond(404, {"error": "not found"})
        except Exception as exc:  # 保证异常也会留下可检索的 ERROR 日志
            log_event("ERROR", "unhandled_exception", method="GET", path=path, error=repr(exc))
            try:
                self._respond(500, {"error": "internal server error"})
            except Exception:
                pass

    # ---- POST -------------------------------------------------------------
    def do_POST(self):
        self._begin("POST")
        path = self._parsed_path
        try:
            if path == "/api/orders":
                self._create_order()
            elif path == "/webhook/alertmanager":
                self._receive_alert()
            else:
                self._respond(404, {"error": "not found"})
        except Exception as exc:
            log_event("ERROR", "unhandled_exception", method="POST", path=path, error=repr(exc))
            try:
                self._respond(500, {"error": "internal server error"})
            except Exception:
                pass

    # ---- 业务处理 ---------------------------------------------------------
    def _list_orders(self):
        conn = db_connect()
        try:
            rows = conn.execute(
                "SELECT id, item, quantity, created_at FROM orders ORDER BY id DESC LIMIT 50"
            ).fetchall()
            orders = [_order_row(row) for row in rows]
        finally:
            conn.close()
        self._respond(200, {"count": len(orders), "orders": orders})

    def _get_order(self, path: str):
        match = re.fullmatch(r"/api/orders/(\d+)", path)
        if not match:
            self._respond(404, {"error": "order not found"})
            return
        order_id = int(match.group(1))
        conn = db_connect()
        try:
            row = conn.execute(
                "SELECT id, item, quantity, created_at FROM orders WHERE id = ?", (order_id,)
            ).fetchone()
        finally:
            conn.close()
        if row is None:
            log_event("ERROR", "order_not_found", order_id=order_id)
            self._respond(404, {"error": "order not found", "order_id": order_id})
            return
        self._respond(200, _order_row(row))

    def _create_order(self):
        body, error = self._read_json()
        if error is not None:
            log_event("ERROR", "invalid_order_payload", reason=error)
            self._respond(400, {"error": "request body must be valid JSON", "reason": error})
            return
        if not isinstance(body, dict):
            log_event("ERROR", "invalid_order_payload", reason="body_not_object")
            self._respond(400, {"error": "JSON object expected"})
            return
        item = body.get("item")
        quantity = body.get("quantity")
        if not isinstance(item, str) or not item.strip() or len(item.strip()) > 80:
            log_event("ERROR", "invalid_order_payload", reason="invalid_item")
            self._respond(400, {"error": "item must be a non-empty string (<=80 chars)"})
            return
        if isinstance(quantity, bool) or not isinstance(quantity, int) or not (1 <= quantity <= 99):
            log_event("ERROR", "invalid_order_payload", reason="invalid_quantity", quantity=quantity)
            self._respond(400, {"error": "quantity must be an integer between 1 and 99"})
            return
        item = item.strip()
        created_at = utc_now()
        conn = db_connect()
        try:
            cursor = conn.execute(
                "INSERT INTO orders (item, quantity, created_at) VALUES (?, ?, ?)",
                (item, quantity, created_at),
            )
            conn.commit()
            order_id = cursor.lastrowid
        finally:
            conn.close()
        METRICS.observe_order_created()
        log_event("INFO", "order_created", order_id=order_id, item=item, quantity=quantity)
        self._respond(
            201,
            {"id": order_id, "item": item, "quantity": quantity, "created_at": created_at},
        )

    def _slow_request(self):
        raw = (self._query.get("ms") or ["100"])[0]
        try:
            delay_ms = int(raw)
        except ValueError:
            log_event("ERROR", "invalid_slow_param", value=raw)
            self._respond(400, {"error": "ms must be an integer between 0 and 3000"})
            return
        delay_ms = max(0, min(delay_ms, 3000))
        time.sleep(delay_ms / 1000.0)
        self._respond(200, {"ok": True, "delay_ms": delay_ms})

    def _list_alerts(self):
        conn = db_connect()
        try:
            rows = conn.execute(
                "SELECT id, received_at, alertname, status, severity, summary "
                "FROM alert_events ORDER BY id DESC LIMIT 50"
            ).fetchall()
            alerts = [_alert_row(row) for row in rows]
        finally:
            conn.close()
        self._respond(200, {"count": len(alerts), "alerts": alerts})

    def _receive_alert(self):
        payload, error = self._read_json()
        if error is not None:
            log_event("ERROR", "invalid_alert_webhook", reason=error)
            self._respond(400, {"error": error})
            return
        alerts = payload.get("alerts") if isinstance(payload, dict) else None
        if not isinstance(alerts, list):
            log_event("ERROR", "invalid_alert_webhook", reason="missing_alerts_list")
            self._respond(400, {"error": "missing alerts list"})
            return
        received_at = utc_now()
        stored = 0
        conn = db_connect()
        try:
            for alert in alerts:
                if not isinstance(alert, dict):
                    continue
                labels = alert.get("labels") or {}
                annotations = alert.get("annotations") or {}
                alertname = str(labels.get("alertname", "unknown"))
                status = str(alert.get("status", payload.get("status", "unknown")))
                severity = str(labels.get("severity", ""))
                summary = str(annotations.get("summary", ""))
                conn.execute(
                    "INSERT INTO alert_events "
                    "(received_at, alertname, status, severity, summary, raw_json) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        received_at,
                        alertname,
                        status,
                        severity,
                        summary,
                        json.dumps(alert, ensure_ascii=False),
                    ),
                )
                METRICS.observe_alert(alertname, status)
                log_event(
                    "INFO" if status == "resolved" else "WARNING",
                    "alert_webhook_received",
                    alertname=alertname,
                    status=status,
                    severity=severity,
                    summary=summary,
                )
                stored += 1
            conn.commit()
        finally:
            conn.close()
        self._respond(200, {"status": "ok", "received": stored})

    # ---- 首页：运行状态与告警通知记录 ------------------------------------
    def _page_home(self):
        conn = db_connect()
        try:
            order_total = conn.execute("SELECT COUNT(*) AS n FROM orders").fetchone()["n"]
            alert_total = conn.execute("SELECT COUNT(*) AS n FROM alert_events").fetchone()["n"]
            firing_total = conn.execute(
                "SELECT COUNT(*) AS n FROM alert_events WHERE lower(status) = 'firing'"
            ).fetchone()["n"]
            resolved_total = conn.execute(
                "SELECT COUNT(*) AS n FROM alert_events WHERE lower(status) = 'resolved'"
            ).fetchone()["n"]
            orders = conn.execute(
                "SELECT id, item, quantity, created_at FROM orders ORDER BY id DESC LIMIT 8"
            ).fetchall()
            alerts = conn.execute(
                "SELECT id, received_at, alertname, status, severity, summary "
                "FROM alert_events ORDER BY id DESC LIMIT 10"
            ).fetchall()
        finally:
            conn.close()

        def order_rows() -> str:
            if not orders:
                return '<tr><td colspan="4" class="empty">暂无订单，请先调用 POST /api/orders</td></tr>'
            parts = []
            for row in orders:
                parts.append(
                    "<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>"
                    % (
                        row["id"],
                        html.escape(str(row["item"])),
                        row["quantity"],
                        html.escape(str(row["created_at"])),
                    )
                )
            return "".join(parts)

        def alert_rows() -> str:
            if not alerts:
                return '<tr><td colspan="5" class="empty">暂无告警通知记录（等待 Alertmanager Webhook）</td></tr>'
            parts = []
            for row in alerts:
                status = str(row["status"]).lower()
                css = "firing" if status == "firing" else "resolved"
                parts.append(
                    "<tr><td>%s</td><td><b>%s</b></td><td><span class='badge %s'>%s</span></td><td>%s</td><td>%s</td></tr>"
                    % (
                        html.escape(str(row["received_at"])),
                        html.escape(str(row["alertname"])),
                        css,
                        html.escape(str(row["status"]).upper()),
                        html.escape(str(row["severity"] or "")),
                        html.escape(str(row["summary"] or "")),
                    )
                )
            return "".join(parts)

        page = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="refresh" content="15">
<title>Cloud Order Demo · 云监控演示应用</title>
<style>
  :root {{ --navy:#0b1f3a; --blue:#1f6feb; --muted:#64748b; --line:#dbe3ee; }}
  * {{ box-sizing: border-box; }}
  body {{ margin:0; background:#eef3f9; color:#172033; font-family:"Microsoft YaHei","PingFang SC","Segoe UI",sans-serif; }}
  header {{ background:linear-gradient(120deg,#0b1f3a 0%,#123c6b 60%,#1f6feb 100%); color:#fff; padding:26px 40px 22px; }}
  header h1 {{ margin:0 0 6px; font-size:27px; letter-spacing:.5px; }}
  header p {{ margin:0; color:#c9dcf5; font-size:14px; }}
  main {{ max-width:1280px; margin:24px auto 40px; padding:0 24px; }}
  .cards {{ display:grid; grid-template-columns:repeat(5,1fr); gap:14px; margin-bottom:22px; }}
  .card {{ background:#fff; border-radius:10px; padding:16px 18px; box-shadow:0 2px 8px rgba(15,38,70,.08); border-top:4px solid var(--blue); }}
  .card .label {{ color:var(--muted); font-size:13px; }}
  .card .value {{ font-size:28px; font-weight:700; margin-top:4px; color:var(--navy); }}
  .card.warn {{ border-top-color:#e65100; }}
  .card.ok {{ border-top-color:#2e7d32; }}
  section {{ background:#fff; border-radius:10px; padding:18px 22px 14px; margin-bottom:20px; box-shadow:0 2px 8px rgba(15,38,70,.08); }}
  h2 {{ margin:0 0 12px; font-size:18px; color:var(--navy); border-left:4px solid var(--blue); padding-left:10px; }}
  table {{ width:100%; border-collapse:collapse; font-size:13.5px; }}
  th {{ text-align:left; background:#f1f5fb; color:#334155; padding:9px 10px; border-bottom:2px solid var(--line); }}
  td {{ padding:9px 10px; border-bottom:1px solid #edf1f6; }}
  td.empty {{ color:#94a3b8; text-align:center; padding:22px; }}
  .badge {{ display:inline-block; padding:2px 10px; border-radius:999px; font-size:12px; font-weight:700; }}
  .badge.firing {{ background:#ffebee; color:#b71c1c; border:1px solid #ef9a9a; }}
  .badge.resolved {{ background:#e8f5e9; color:#1b5e20; border:1px solid #a5d6a7; }}
  .links a {{ display:inline-block; margin-right:16px; color:#1f6feb; text-decoration:none; font-weight:600; }}
  .endpoints {{ font-family:Consolas,monospace; font-size:13px; line-height:1.85; color:#334155; }}
  .foot {{ color:#7c8aa0; font-size:12px; text-align:center; margin-top:22px; }}
</style>
</head>
<body>
<header>
  <h1>Cloud Order Demo <span style="font-weight:400;font-size:18px;color:#a9c7ee;">· 云监控演示应用</span></h1>
  <p>课程设计选题三 · 云监控与可观测性平台 &nbsp;|&nbsp; service={SERVICE_NAME} &nbsp;|&nbsp; version={APP_VERSION} &nbsp;|&nbsp; generated_at={utc_now()}</p>
</header>
<main>
  <div class="cards">
    <div class="card"><div class="label">持久化订单总数</div><div class="value">{order_total}</div></div>
    <div class="card"><div class="label">告警通知事件总数</div><div class="value">{alert_total}</div></div>
    <div class="card warn"><div class="label">Firing 通知</div><div class="value">{firing_total}</div></div>
    <div class="card ok"><div class="label">Resolved 通知</div><div class="value">{resolved_total}</div></div>
    <div class="card"><div class="label">业务状态</div><div class="value" style="color:#2e7d32;font-size:24px;">● 运行中</div></div>
  </div>

  <section>
    <h2>最近告警通知记录（Alertmanager → /webhook/alertmanager → SQLite）</h2>
    <table>
      <thead><tr><th>接收时间（UTC）</th><th>告警名称</th><th>状态</th><th>级别</th><th>摘要</th></tr></thead>
      <tbody>{alert_rows()}</tbody>
    </table>
  </section>

  <section>
    <h2>最近订单（SQLite · orders 表）</h2>
    <table>
      <thead><tr><th>订单号</th><th>商品</th><th>数量</th><th>创建时间（UTC）</th></tr></thead>
      <tbody>{order_rows()}</tbody>
    </table>
  </section>

  <section>
    <h2>可观测性入口</h2>
    <div class="links">
      <a href="http://localhost:3000/d/cloud-monitoring-overview">Grafana 云监控总览</a>
      <a href="http://localhost:3000/d/container-app-monitoring">容器与应用监控</a>
      <a href="http://localhost:9090/targets">Prometheus Targets</a>
      <a href="http://localhost:9090/alerts">Prometheus Alerts</a>
      <a href="http://localhost:9093">Alertmanager</a>
    </div>
  </section>

  <section>
    <h2>API 与自定义指标（/metrics 由 Prometheus cloud-app 任务抓取）</h2>
    <div class="endpoints">
      GET&nbsp; /healthz &nbsp;→ 健康检查 &nbsp;|&nbsp; GET /api/orders → 查询订单 &nbsp;|&nbsp; GET /api/orders/&lt;id&gt; → 查询单个订单<br>
      POST /api/orders &nbsp;→ 创建订单，请求体：{{"item":"notebook","quantity":2}}<br>
      GET&nbsp; /api/slow?ms=50 → 模拟慢请求（用于 HTTP 压测） &nbsp;|&nbsp; GET /api/alerts → 告警通知记录<br>
      GET&nbsp; /metrics → app_requests_total、app_request_duration_seconds、app_orders_created_total、app_db_orders_count、app_alert_notifications_total 等指标
    </div>
  </section>
  <div class="foot">Cloud Order Demo · 云计算应用技术课程设计 · 首页每 15 秒自动刷新</div>
</main>
</body>
</html>
"""
        self._respond(200, page, "text/html; charset=utf-8")


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def main() -> int:
    init_db()
    log_event("INFO", "service_start", service=SERVICE_NAME, version=APP_VERSION, port=PORT, db=DB_PATH)
    httpd = Server(("0.0.0.0", PORT), Handler)
    try:
        httpd.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
        log_event("INFO", "service_stop", service=SERVICE_NAME)
    return 0


if __name__ == "__main__":
    sys.exit(main())
