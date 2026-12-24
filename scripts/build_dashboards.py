#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build_dashboards.py —— 生成三块 Grafana 仪表盘的 JSON 模型
（纯标准库；生成的 JSON 已随项目提交在 grafana/dashboards/ 下，重新生成即可复现）
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "grafana" / "dashboards"
OUT.mkdir(parents=True, exist_ok=True)

PROM = {"type": "prometheus", "uid": "prometheus"}
LOKI = {"type": "loki", "uid": "loki"}


def target(expr: str, legend: str = "", ref_id: str = "A", instant: bool = False, ds=PROM) -> dict:
    return {
        "datasource": ds,
        "editorMode": "code",
        "expr": expr,
        "legendFormat": legend,
        "range": not instant,
        "instant": instant,
        "refId": ref_id,
    }


def thresholds(steps=None):
    steps = steps or [{"color": "green", "value": None}]
    return {"mode": "absolute", "steps": steps}


def stat(pid, title, expr, x, y, w=4, h=4, unit="none", decimals=2, steps=None, desc="", legend=""):
    return {
        "id": pid,
        "type": "stat",
        "title": title,
        "description": desc,
        "datasource": PROM,
        "gridPos": {"h": h, "w": w, "x": x, "y": y},
        "targets": [target(expr, legend, instant=True)],
        "fieldConfig": {
            "defaults": {
                "color": {"mode": "thresholds"},
                "decimals": decimals,
                "mappings": [],
                "thresholds": thresholds(steps),
                "unit": unit,
            },
            "overrides": [],
        },
        "options": {
            "colorMode": "value",
            "graphMode": "none",
            "justifyMode": "auto",
            "orientation": "auto",
            "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
            "textMode": "auto",
        },
    }


def ts(pid, title, targets, x, y, w=12, h=8, unit="none", decimals=2, line_steps=None, desc="",
       legend_calcs=None, fill=10, legend_display="table", soft_max=None):
    custom = {
        "axisBorderShow": False,
        "axisCenteredZero": False,
        "axisColorMode": "text",
        "axisLabel": "",
        "axisPlacement": "auto",
        "barAlignment": 0,
        "drawStyle": "line",
        "fillOpacity": fill,
        "gradientMode": "none",
        "hideFrom": {"legend": False, "tooltip": False, "viz": False},
        "lineInterpolation": "linear",
        "lineWidth": 2,
        "pointSize": 5,
        "scaleDistribution": {"type": "linear"},
        "showPoints": "never",
        "spanNulls": False,
        "stacking": {"group": "A", "mode": "none"},
        "thresholdsStyle": {"mode": "line" if line_steps else "off"},
    }
    if soft_max is not None:
        custom["axisSoftMax"] = soft_max
    default = {
        "color": {"mode": "palette-classic"},
        "custom": custom,
        "decimals": decimals,
        "mappings": [],
        "thresholds": thresholds(line_steps),
        "unit": unit,
    }
    if unit == "percent":
        default["min"] = 0
        if soft_max is None:
            default["max"] = 100
    return {
        "id": pid,
        "type": "timeseries",
        "title": title,
        "description": desc,
        "datasource": PROM,
        "gridPos": {"h": h, "w": w, "x": x, "y": y},
        "targets": targets,
        "fieldConfig": {"defaults": default, "overrides": []},
        "options": {
            "legend": {
                "calcs": legend_calcs or ["lastNotNull", "max", "mean"],
                "displayMode": legend_display,
                "placement": "bottom",
                "showLegend": True,
            },
            "tooltip": {"mode": "multi", "sort": "desc"},
        },
    }


def logs(pid, title, expr, y, h=12, desc=""):
    return {
        "id": pid,
        "type": "logs",
        "title": title,
        "description": desc,
        "datasource": LOKI,
        "gridPos": {"h": h, "w": 24, "x": 0, "y": y},
        "targets": [
            {
                "datasource": LOKI,
                "editorMode": "code",
                "expr": expr,
                "queryType": "range",
                "refId": "A",
            }
        ],
        "fieldConfig": {"defaults": {"custom": {}}, "overrides": []},
        "options": {
            "dedupStrategy": "none",
            "enableLogDetails": True,
            "prettifyLogMessage": False,
            "showCommonLabels": False,
            "showLabels": True,
            "showTime": True,
            "sortOrder": "Descending",
            "wrapLogMessage": True,
        },
    }


def dashboard(uid, title, panels, refresh="5s", time_from="now-30m", tags=None):
    return {
        "annotations": {
            "list": [
                {
                    "builtIn": 1,
                    "datasource": {"type": "grafana", "uid": "-- Grafana --"},
                    "enable": True,
                    "hide": True,
                    "iconColor": "rgba(0, 211, 255, 1)",
                    "name": "Annotations & Alerts",
                    "type": "dashboard",
                }
            ]
        },
        "editable": True,
        "fiscalYearStartMonth": 0,
        "graphTooltip": 1,
        "links": [],
        "panels": panels,
        "refresh": refresh,
        "schemaVersion": 38,
        "tags": tags or ["云监控", "Prometheus", "Grafana", "Loki"],
        "templating": {"list": []},
        "time": {"from": time_from, "to": "now"},
        "timepicker": {"refresh_intervals": ["5s", "10s", "30s", "1m", "5m"]},
        "timezone": "browser",
        "title": title,
        "uid": uid,
        "version": 1,
        "weekStart": "",
    }


# --------------------------------------------------------------------------- #
# 仪表盘 1：云监控总览（宿主机 + 告警状态 + 业务概览）
# --------------------------------------------------------------------------- #
CPU_EXPR = '100 - (avg(rate(node_cpu_seconds_total{mode="idle"}[1m])) * 100)'
MEM_EXPR = '(1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes) * 100'
DISK_EXPR = 'max((1 - node_filesystem_avail_bytes{fstype!~"tmpfs|overlay|squashfs",mountpoint!~"/var/lib/docker.*"} / node_filesystem_size_bytes{fstype!~"tmpfs|overlay|squashfs",mountpoint!~"/var/lib/docker.*"}) * 100)'
RX_EXPR = 'sum(rate(node_network_receive_bytes_total{device!~"lo|docker0|veth.*|br-.*"}[1m])) * 8'
TX_EXPR = 'sum(rate(node_network_transmit_bytes_total{device!~"lo|docker0|veth.*|br-.*"}[1m])) * 8'

overview_panels = [
    stat(1, "宿主机 CPU 使用率", CPU_EXPR, 0, 0, unit="percent", decimals=2,
         steps=[{"color": "green", "value": None}, {"color": "orange", "value": 40}, {"color": "red", "value": 60}],
         desc="100 - 平均空闲率；告警阈值 60%，持续 30s 触发 HighCPUUsage"),
    stat(2, "宿主机内存使用率", MEM_EXPR, 4, 0, unit="percent", decimals=2,
         steps=[{"color": "green", "value": None}, {"color": "orange", "value": 70}, {"color": "red", "value": 85}],
         desc="1 - MemAvailable / MemTotal"),
    stat(3, "磁盘使用率（数据分区）", DISK_EXPR, 8, 0, unit="percent", decimals=2,
         steps=[{"color": "green", "value": None}, {"color": "orange", "value": 75}, {"color": "red", "value": 90}],
         desc="排除 tmpfs/overlay 与 Docker 内部目录后的 ext4 数据分区已用比例（本实验环境为 /mnt/sda1）"),
    stat(4, "在线采集目标", "sum(up == 1)", 12, 0, decimals=0,
         steps=[{"color": "red", "value": None}, {"color": "orange", "value": 3}, {"color": "green", "value": 4}],
         desc="Prometheus 四个抓取任务中 UP 的数量：prometheus / node-exporter / cadvisor / cloud-app"),
    stat(5, "当前 Firing 告警数", 'sum(ALERTS{alertstate="firing"}) or vector(0)', 16, 0, decimals=0,
         steps=[{"color": "green", "value": None}, {"color": "red", "value": 1}],
         desc="Prometheus ALERTS 序列中 alertstate=firing 的数量"),
    stat(6, "业务订单总数（SQLite）", "max(app_db_orders_count)", 20, 0, decimals=0,
         steps=[{"color": "green", "value": None}],
         desc="cloud-app 自定义业务指标 app_db_orders_count，来自 SQLite orders 表"),
    ts(7, "宿主机 CPU 使用率与阈值线（%）", [target(CPU_EXPR, "CPU 使用率")], 0, 4, unit="percent", decimals=2,
       line_steps=[{"color": "green", "value": None}, {"color": "orange", "value": 40}, {"color": "red", "value": 60}],
       desc="橙色阈值线 40%，红色告警阈值线 60%；压测时曲线升高并越过红线"),
    ts(8, "宿主机内存使用率（%）", [target(MEM_EXPR, "内存使用率")], 12, 4, unit="percent", decimals=2,
       line_steps=[{"color": "green", "value": None}, {"color": "orange", "value": 70}, {"color": "red", "value": 85}],
       desc="内存告警阈值 85%（持续 1 分钟）"),
    ts(9, "磁盘使用率与阈值线（%）", [target(DISK_EXPR, "ext4 数据分区")], 0, 12, unit="percent", decimals=2,
       line_steps=[{"color": "green", "value": None}, {"color": "orange", "value": 75}, {"color": "red", "value": 90}],
       desc="ext4 数据分区使用率与阈值线（75% / 90%）；已排除 tmpfs 与 Docker 内部挂载"),
    ts(10, "宿主机网络吞吐（bps）", [target(RX_EXPR, "入站流量"), target(TX_EXPR, "出站流量", "B")], 12, 12,
       unit="bps", decimals=2, fill=20, desc="node_network_receive/transmit_bytes_total 的每秒速率（bit/s）"),
]

# --------------------------------------------------------------------------- #
# 仪表盘 2：容器与应用监控（cAdvisor + 自定义业务指标）
# --------------------------------------------------------------------------- #
APP_AVG = "sum(rate(app_request_duration_seconds_sum[1m])) / clamp_min(sum(rate(app_request_duration_seconds_count[1m])), 0.000001)"
APP_P95 = "histogram_quantile(0.95, sum(rate(app_request_duration_seconds_bucket[1m])) by (le))"

app_panels = [
    stat(1, "订单总数（SQLite 持久化）", "max(app_db_orders_count)", 0, 0, w=6, decimals=0,
         steps=[{"color": "green", "value": None}], desc="app_db_orders_count：orders 表中的订单数"),
    stat(2, "应用请求总数", "sum(app_requests_total)", 6, 0, w=6, decimals=0,
         steps=[{"color": "green", "value": None}], desc="app_requests_total：应用启动以来的请求总数"),
    stat(3, "近 1 分钟平均响应时间", APP_AVG, 12, 0, w=6, unit="s", decimals=3,
         steps=[{"color": "green", "value": None}, {"color": "orange", "value": 0.1}, {"color": "red", "value": 0.5}],
         desc="由 app_request_duration_seconds 直方图计算"),
    stat(4, "告警通知累计（Firing + Resolved）", "sum(app_alert_notifications_total) or vector(0)", 18, 0, w=6, decimals=0,
         steps=[{"color": "green", "value": None}, {"color": "orange", "value": 1}],
         desc="cloud-app 收到的 Alertmanager Webhook 通知累计条数"),
    ts(5, "容器 CPU 使用量 Top 6（核）",
       [target('topk(6, sum(rate(container_cpu_usage_seconds_total{name!=""}[1m])) by (name))', "{{name}}")],
       0, 4, h=9, unit="none", decimals=3, fill=15,
       legend_display="list", legend_calcs=["max"],
       desc="cAdvisor 容器级 CPU 使用量（CPU 核数）；4 个 worker 满载时 loadgen 约 4 核"),
    ts(6, "容器内存工作集 Top 6（cAdvisor）",
       [target('topk(6, sum(container_memory_working_set_bytes{name!=""}) by (name))', "{{name}}")],
       12, 4, h=9, unit="bytes", decimals=0, fill=15,
       legend_display="list", legend_calcs=["max"],
       desc="cAdvisor 容器级内存工作集（working set）"),
    ts(7, "应用请求速率 Top 5（路径 / 状态码）",
       [target('topk(5, sum(rate(app_requests_total[1m])) by (path,status))', "{{path}} · {{status}}")],
       0, 13, h=9, unit="reqps", decimals=2, fill=15,
       legend_display="list", legend_calcs=["max"],
       desc="cloud-app 自定义指标 app_requests_total 的一分钟速率（取当前 Top 5 路径与状态码组合）"),
    ts(8, "应用响应时间：平均与 P95",
       [target(APP_AVG, "平均响应时间"), target(APP_P95, "P95 响应时间", "B")],
       12, 13, h=9, unit="s", decimals=3, fill=10,
       line_steps=[{"color": "green", "value": None}, {"color": "orange", "value": 0.1}, {"color": "red", "value": 0.5}],
       desc="由 app_request_duration_seconds 直方图计算；HTTP 压测时可见延迟抬升"),
    ts(9, "业务状态：订单总数与告警通知事件数",
       [target("app_db_orders_count", "订单总数（SQLite）"), target("app_alert_events_count", "告警通知事件数（SQLite）", "B")],
       0, 22, h=9, unit="none", decimals=0, fill=5,
       desc="两个来自 SQLite 的业务/告警持久化计数，随 API 调用与 Webhook 通知阶梯上升"),
    ts(10, "告警通知计数（按状态）",
       [target("sum(app_alert_notifications_total) by (status)", "{{status}}")],
       12, 22, h=9, unit="none", decimals=0, fill=25,
       desc="Alertmanager Webhook 收到的 firing / resolved 通知次数（进程内计数）"),
]

# --------------------------------------------------------------------------- #
# 仪表盘 3：日志检索（Loki + Promtail）
# --------------------------------------------------------------------------- #
log_panels = [
    logs(1, "cloud-app 容器日志（全部）", '{job="docker", container="cloud-app"}', 0, h=12,
         desc="Loki 查询：{job=\"docker\", container=\"cloud-app\"}，由 Promtail 通过 docker.sock 自动发现并采集"),
    logs(2, "关键词过滤：level=ERROR", '{job="docker", container="cloud-app"} |= "ERROR"', 12, h=12,
         desc="LogQL 关键字过滤：|= \"ERROR\"，用于快速定位异常/错误日志"),
]

dashboards = [
    ("cloud-monitoring-overview.json", dashboard("cloud-monitoring-overview", "云监控总览", overview_panels)),
    ("container-app-monitoring.json", dashboard("container-app-monitoring", "容器与应用监控", app_panels)),
    ("log-search.json", dashboard("cloud-app-logs", "日志检索（Loki）", log_panels, refresh="10s", time_from="now-1h",
                                  tags=["日志", "Loki", "LogQL"])),
]

for filename, model in dashboards:
    path = OUT / filename
    path.write_text(json.dumps(model, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("wrote", path, "panels", len(model["panels"]))
