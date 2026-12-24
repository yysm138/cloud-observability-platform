-- 订单演示服务 SQLite 数据库结构
-- 数据库默认位于命名卷 app_data 的 /app/data/orders.db

PRAGMA journal_mode = WAL;
PRAGMA synchronous = NORMAL;

-- 业务表：演示订单，用于把应用指标与真实业务状态关联起来
CREATE TABLE IF NOT EXISTS orders (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    item        TEXT    NOT NULL,
    quantity    INTEGER NOT NULL CHECK (quantity BETWEEN 1 AND 99),
    created_at  TEXT    NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_orders_created_at ON orders (created_at);

-- 告警通知表：保存 Alertmanager Webhook 推送的 firing / resolved 事件
CREATE TABLE IF NOT EXISTS alert_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    received_at TEXT    NOT NULL,
    alertname   TEXT    NOT NULL,
    status      TEXT    NOT NULL,
    severity    TEXT,
    summary     TEXT,
    raw_json    TEXT    NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_alert_events_received_at ON alert_events (received_at);
