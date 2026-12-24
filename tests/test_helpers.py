# -*- coding: utf-8 -*-
"""纯函数与配置文件测试。"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class HelperTests(unittest.TestCase):
    def test_loadgen_percentile(self):
        sys.path.insert(0, str(ROOT / "loadgen"))
        import loadgen

        values = [0.01, 0.02, 0.03, 0.04, 0.05, 0.06, 0.07, 0.08, 0.09, 0.10]
        self.assertAlmostEqual(loadgen._percentile(values, 50), 0.05, places=6)
        self.assertAlmostEqual(loadgen._percentile(values, 95), 0.10, places=6)
        self.assertEqual(loadgen._percentile([], 95), 0.0)

    def test_yaml_text_contains_required_jobs_and_alerts(self):
        prom = (ROOT / "prometheus" / "prometheus.yml").read_text(encoding="utf-8")
        for job in ["prometheus", "node-exporter", "cadvisor", "cloud-app"]:
            self.assertIn(job, prom)
        self.assertIn("scrape_interval: 15s", prom)
        self.assertIn("alertmanager:9093", prom)
        rules = (ROOT / "prometheus" / "alert.rules.yml").read_text(encoding="utf-8")
        for alert in ["HighCPUUsage", "HighMemoryUsage", "InstanceDown"]:
            self.assertIn(alert, rules)
        self.assertIn("for: 30s", rules)
        self.assertIn("> 60", rules)

    def test_dashboards_are_valid_json_and_have_thresholds(self):
        dash_dir = ROOT / "grafana" / "dashboards"
        files = sorted(dash_dir.glob("*.json"))
        self.assertEqual(len(files), 3)
        uids = set()
        for path in files:
            model = json.loads(path.read_text(encoding="utf-8"))
            uids.add(model["uid"])
            self.assertGreaterEqual(len(model["panels"]), 2)
            for panel in model["panels"]:
                self.assertIn("id", panel)
                self.assertIn("title", panel)
                self.assertIn("gridPos", panel)
        self.assertEqual(uids, {"cloud-monitoring-overview", "container-app-monitoring", "cloud-app-logs"})
        overview = json.loads((dash_dir / "cloud-monitoring-overview.json").read_text(encoding="utf-8"))
        cpu = next(p for p in overview["panels"] if p["id"] == 7)
        self.assertEqual(cpu["fieldConfig"]["defaults"]["custom"]["thresholdsStyle"]["mode"], "line")
        values = [s["value"] for s in cpu["fieldConfig"]["defaults"]["thresholds"]["steps"]]
        self.assertIn(40, values)
        self.assertIn(60, values)

    def test_compose_declares_core_services_and_testing_profile(self):
        compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
        for svc in ["prometheus:", "alertmanager:", "cloud-app:", "node-exporter:", "cadvisor:", "loki:", "promtail:", "grafana:", "loadgen:"]:
            self.assertIn(svc, compose)
        self.assertIn('profiles: ["testing"]', compose)
        for vol in ["prometheus_data", "grafana_data", "loki_data", "app_data", "alertmanager_data"]:
            self.assertIn(vol, compose)
        self.assertNotIn(":latest", compose)

    def test_sqlite_schema_has_two_tables(self):
        schema = (ROOT / "demo-app" / "schema.sql").read_text(encoding="utf-8")
        self.assertIn("CREATE TABLE IF NOT EXISTS orders", schema)
        self.assertIn("CREATE TABLE IF NOT EXISTS alert_events", schema)
        self.assertIn("CHECK (quantity BETWEEN 1 AND 99)", schema)


if __name__ == "__main__":
    unittest.main(verbosity=2)
