# -*- coding: utf-8 -*-
"""cloud-app 单元/接口测试：使用临时 SQLite 数据库与随机端口，不影响运行中的数据。"""
import json
import os
import re
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEMO_APP = ROOT / "demo-app"


class CloudAppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        os.environ["DB_PATH"] = str(Path(cls.tmp.name) / "orders.db")
        os.environ["PORT"] = "0"
        sys.path.insert(0, str(DEMO_APP))
        import app  # noqa: E402

        cls.app = app
        app.log_event = lambda *a, **k: None  # 测试输出保持简洁
        app.init_db()
        cls.server = app.Server(("127.0.0.1", 0), app.Handler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=3)
        cls.tmp.cleanup()

    def setUp(self):
        conn = self.app.db_connect()
        conn.execute("DELETE FROM orders")
        conn.execute("DELETE FROM alert_events")
        conn.execute("DELETE FROM sqlite_sequence")
        conn.commit()
        conn.close()
        self.app.METRICS = self.app.MetricsRegistry()

    def request(self, method, path, payload=None, raw=None):
        url = f"http://127.0.0.1:{self.port}{path}"
        data = None
        headers = {"Content-Type": "application/json"}
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
        if raw is not None:
            data = raw
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.status, resp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read().decode("utf-8", "replace")

    def test_health_and_home(self):
        status, body = self.request("GET", "/healthz")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["status"], "ok")
        status, body = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("Cloud Order Demo", body)
        self.assertIn("最近告警通知记录", body)

    def test_create_query_and_persist_order(self):
        status, body = self.request("POST", "/api/orders", {"item": "notebook", "quantity": 2})
        self.assertEqual(status, 201)
        obj = json.loads(body)
        self.assertEqual(obj["item"], "notebook")
        self.assertEqual(obj["quantity"], 2)
        status, body = self.request("GET", "/api/orders")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["count"], 1)
        status, body = self.request("GET", f"/api/orders/{obj['id']}")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["item"], "notebook")
        conn = self.app.db_connect()
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0], 1)
        conn.close()

    def test_invalid_inputs_and_unknown_route(self):
        self.assertEqual(self.request("POST", "/api/orders", {"item": "bad", "quantity": 0})[0], 400)
        self.assertEqual(self.request("POST", "/api/orders", {"item": "", "quantity": 1})[0], 400)
        self.assertEqual(self.request("POST", "/api/orders", {"item": "x", "quantity": True})[0], 400)
        self.assertEqual(self.request("POST", "/api/orders", raw=b"{bad json")[0], 400)
        self.assertEqual(self.request("GET", "/api/orders/999999")[0], 404)
        self.assertEqual(self.request("GET", "/api/slow?ms=abc")[0], 400)
        self.assertEqual(self.request("GET", "/not-exist")[0], 404)

    def test_custom_metrics_format(self):
        self.request("POST", "/api/orders", {"item": "mouse", "quantity": 1})
        self.request("GET", "/api/slow?ms=20")
        status, body = self.request("GET", "/metrics")
        self.assertEqual(status, 200)
        for name in ["app_info", "app_inflight_requests", "app_requests_total", "app_request_duration_seconds_bucket",
                     "app_request_duration_seconds_sum", "app_request_duration_seconds_count", "app_orders_created_total",
                     "app_alert_notifications_total", "app_db_orders_count", "app_alert_events_count"]:
            self.assertIn(name, body)
        self.assertIn('path="/api/orders",status="201"', body)
        self.assertIn('path="/api/slow",status="200"', body)
        self.assertNotIn('path="/metrics"', body)
        self.assertIn("app_orders_created_total 1", body)
        self.assertIn("app_db_orders_count 1", body)
        self.assertIn("app_inflight_requests 0", body)
        buckets = [int(x) for x in re.findall(r'app_request_duration_seconds_bucket\{le="[^"]+"\} (\d+)', body)]
        self.assertEqual(buckets, sorted(buckets))

    def test_alertmanager_webhook_firing_and_resolved(self):
        payload = {
            "version": "4",
            "status": "firing",
            "receiver": "cloud-app-webhook",
            "alerts": [{
                "status": "firing",
                "labels": {"alertname": "HighCPUUsage", "severity": "warning"},
                "annotations": {"summary": "宿主机 CPU 使用率超过阈值"},
            }],
        }
        status, body = self.request("POST", "/webhook/alertmanager", payload)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["received"], 1)
        payload["status"] = "resolved"
        payload["alerts"][0]["status"] = "resolved"
        self.assertEqual(self.request("POST", "/webhook/alertmanager", payload)[0], 200)
        status, body = self.request("GET", "/api/alerts")
        alerts = json.loads(body)["alerts"]
        self.assertEqual(len(alerts), 2)
        self.assertEqual({a["status"] for a in alerts}, {"firing", "resolved"})
        status, body = self.request("GET", "/metrics")
        self.assertIn('app_alert_notifications_total{alertname="HighCPUUsage",status="firing"} 1', body)
        self.assertIn('app_alert_notifications_total{alertname="HighCPUUsage",status="resolved"} 1', body)
        self.assertIn("app_alert_events_count 2", body)

    def test_invalid_webhook_rejected(self):
        self.assertEqual(self.request("POST", "/webhook/alertmanager", {"no_alerts": 1})[0], 400)
        self.assertEqual(self.request("POST", "/webhook/alertmanager", raw=b"not-json")[0], 400)


if __name__ == "__main__":
    unittest.main(verbosity=2)
