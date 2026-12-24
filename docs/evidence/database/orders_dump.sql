-- cloud-app SQLite 数据库导出（实际运行数据）
-- 导出时间：2026-12-24 UTC；表 orders 与 alert_events
BEGIN TRANSACTION;
CREATE TABLE alert_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    received_at TEXT    NOT NULL,
    alertname   TEXT    NOT NULL,
    status      TEXT    NOT NULL,
    severity    TEXT,
    summary     TEXT,
    raw_json    TEXT    NOT NULL
);
CREATE TABLE orders (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    item        TEXT    NOT NULL,
    quantity    INTEGER NOT NULL CHECK (quantity BETWEEN 1 AND 99),
    created_at  TEXT    NOT NULL
);
INSERT INTO orders (id,item,quantity,created_at) VALUES (1,'notebook',2,'2026-12-24T11:54:19Z');
INSERT INTO orders (id,item,quantity,created_at) VALUES (2,'mouse',1,'2026-12-24T11:54:19Z');
INSERT INTO orders (id,item,quantity,created_at) VALUES (3,'keyboard',3,'2026-12-24T11:54:19Z');
INSERT INTO orders (id,item,quantity,created_at) VALUES (4,'headset',1,'2026-12-24T11:54:19Z');
INSERT INTO orders (id,item,quantity,created_at) VALUES (5,'monitor',2,'2026-12-24T11:54:19Z');
INSERT INTO orders (id,item,quantity,created_at) VALUES (6,'notebook',2,'2026-12-24T11:55:23Z');
INSERT INTO orders (id,item,quantity,created_at) VALUES (7,'mouse',1,'2026-12-24T11:55:23Z');
INSERT INTO orders (id,item,quantity,created_at) VALUES (8,'keyboard',3,'2026-12-24T11:55:23Z');
INSERT INTO orders (id,item,quantity,created_at) VALUES (9,'headset',1,'2026-12-24T11:55:23Z');
INSERT INTO orders (id,item,quantity,created_at) VALUES (10,'monitor',2,'2026-12-24T11:55:23Z');
INSERT INTO alert_events (id,received_at,alertname,status,severity,summary,raw_json) VALUES (1,'2026-12-24T11:57:39Z','HighCPUUsage','firing','warning','宿主机 CPU 使用率超过阈值','{"status": "firing", "labels": {"alertname": "HighCPUUsage", "component": "host", "monitor": "cloud-observability", "severity": "warning"}, "annotations": {"description": "节点  的 CPU 使用率持续 30 秒高于 60%，当前值为 100.00%。请检查是否有异常进程。", "summary": "宿主机 CPU 使用率超过阈值"}, "startsAt": "2026-12-24T11:57:34.221Z", "endsAt": "0001-01-01T00:00:00Z", "generatorURL": "http://15b8b1e63716:9090/graph?g0.expr=100+-+%28avg%28rate%28node_cpu_seconds_total%7Bmode%3D%22idle%22%7D%5B1m%5D%29%29+%2A+100%29+%3E+60&g0.tab=1", "fingerprint": "a1aaf2f599ab7440"}');
INSERT INTO alert_events (id,received_at,alertname,status,severity,summary,raw_json) VALUES (2,'2026-12-24T11:59:24Z','HighCPUUsage','resolved','warning','宿主机 CPU 使用率超过阈值','{"status": "resolved", "labels": {"alertname": "HighCPUUsage", "component": "host", "monitor": "cloud-observability", "severity": "warning"}, "annotations": {"description": "节点  的 CPU 使用率持续 30 秒高于 60%，当前值为 82.90%。请检查是否有异常进程。", "summary": "宿主机 CPU 使用率超过阈值"}, "startsAt": "2026-12-24T11:57:34.221Z", "endsAt": "2026-12-24T11:59:19.221Z", "generatorURL": "http://15b8b1e63716:9090/graph?g0.expr=100+-+%28avg%28rate%28node_cpu_seconds_total%7Bmode%3D%22idle%22%7D%5B1m%5D%29%29+%2A+100%29+%3E+60&g0.tab=1", "fingerprint": "a1aaf2f599ab7440"}');
COMMIT;
