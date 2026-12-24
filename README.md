# 云监控与可观测性平台（云计算应用技术 · 选题三）

> 基于 **Prometheus + Grafana + Loki** 的 Docker 云监控与可观测性平台课程设计。
> 课程：云计算应用技术 · 2026—2027 学年第 1 学期 · 选题三
> 作者：卓仕超（202406110143，计科2401）
> GitHub 仓库：https://github.com/yysm138/cloud-observability-platform

---

## 一、项目简介

本项目使用 Docker Compose 一键部署一套完整的开源监控栈，采集宿主机和容器的 CPU、内存、磁盘、网络指标，在 Grafana 中展示带阈值线的仪表盘；配置 Prometheus 告警规则，经 Alertmanager 以 Webhook 将 **firing / resolved** 通知推送到自研业务应用并写入 SQLite；使用 Promtail 自动发现并采集全部容器日志，推送至 Loki 后在 Grafana Explore 中用 LogQL 检索；最后用自研的轻量压测工具 loadgen 做 CPU 与 HTTP 压测，用真实截图和量化数据验证监控效果。

### 完成的功能（对应课程选题三验收表）

| 验收项 | 实现方式 | 证据 |
|---|---|---|
| 监控栈部署 | 8 个常驻容器：Prometheus、Alertmanager、node-exporter、cAdvisor、Grafana、Loki、Promtail、cloud-app | [图 4.1 容器运行状态](docs/screenshots/01-containers-running.png) |
| 指标采集 | 4 个 scrape job，抓取间隔 15 s，保留 15 天；宿主机 + 容器 + 业务三层指标 | [图 4.2 Targets 4/4 UP](docs/screenshots/02-prometheus-targets.png) |
| 可视化仪表盘 | 3 块自动供给的仪表盘：云监控总览、容器与应用监控、日志检索；阈值线 + 时间范围选择 + 5 s 自动刷新 | [图 4.3 压测前基线](docs/screenshots/03-grafana-overview-baseline.png)、[图 4.8 容器与应用](docs/screenshots/08-container-app-cpu-test.png) |
| 告警规则与闭环 | HighCPUUsage（>60%，30 s）等 3 条规则；Alertmanager → Webhook → SQLite **firing/resolved** 双通知 | [图 4.4 压测曲线](docs/screenshots/04-grafana-overview-cpu-test.png)、[图 4.5 Prometheus Firing](docs/screenshots/05-prometheus-alerts-firing.png)、[图 4.7 cloud-app 通知历史](docs/screenshots/07-cloud-app-alert-history.png) |
| 日志集中收集 | Promtail `docker_sd_configs` 自动发现容器，Loki 存储；Grafana Explore + 日志仪表盘 | [图 4.10 Explore 查询](docs/screenshots/10-grafana-explore-error-logs.png)、[图 4.11 日志仪表盘](docs/screenshots/11-grafana-log-dashboard.png) |
| 压测验证 | 自研 loadgen：CPU 4 worker × 150 s；HTTP 8 并发 × 90 s | 详见 [docs/测试用例与结果.md](docs/测试用例与结果.md) 与 `docs/evidence/` |

### 实测亮点

- 4 个抓取目标 **全部 UP**（prometheus / node-exporter / cadvisor / cloud-app）。
- CPU 压测：宿主机 CPU 由基线均值 **5.98% → 100%**（100% 平台期约 100 s）；`HighCPUUsage` 经历 `inactive → pending → firing → inactive`；Alertmanager 分别在 **19:57:39** 和 **19:59:24** 送达 **firing / resolved** 通知并写入 SQLite；完全恢复后回到约 **5%**。
- 容器层面 cAdvisor 显示 `loadgen-cpu` 峰值 **3.835 核**（4 vCPU 的 95.9%），与宿主机 100% 相互印证。
- HTTP 压测：**12147 次请求全部成功、0 错误**，吞吐 **134.73 req/s**，客户端平均 **59.35 ms**、P95 **67.41 ms**、P99 **85.46 ms**；应用请求总数增量 12147 与压测器计数完全一致。
- 日志检索：`{job="docker", container="cloud-app"} |= "ERROR"` 返回 6 条 ERROR 日志；全部日志仪表盘可见 service_start、order_created、alert_webhook_received 等结构化日志。

> 详细实验数据、时间线、截图与 CSV/JSON 原始证据见 [docs/测试用例与结果.md](docs/测试用例与结果.md) 和 [docs/evidence/](docs/evidence/)。

---

## 二、系统架构

![平台总体架构](docs/screenshots/00-architecture.png)

- **数据源层**：Linux 虚拟机、Docker 容器、cloud-app 业务服务、Docker 容器日志。
- **采集与处理层**：node-exporter（宿主机指标）、cAdvisor（容器指标）、cloud-app `/metrics`（自定义业务指标）、Promtail（容器日志采集）。
- **存储、规则与告警层**：Prometheus（TSDB + PromQL + 告警规则评估）、Loki（日志存储与 LogQL）、Alertmanager（分组、静默、Webhook 通知）。
- **可视化与通知层**：Grafana（3 块仪表盘、Explore 日志检索）、cloud-app Webhook 接收端（写入 SQLite 的 `alert_events` 表，首页展示 firing/resolved 历史）。

部署与验证流程图见 [docs/screenshots/00-flowchart.png](docs/screenshots/00-flowchart.png)。

### 核心组件与端口

| 组件 | 镜像 | 端口 | 说明 |
|---|---|---|---|
| Prometheus | `prom/prometheus:v2.47.0` | 9090 | 指标抓取、TSDB、PromQL、规则评估 |
| Alertmanager | `prom/alertmanager:v0.26.0` | 9093 | 告警路由与 Webhook 通知 |
| node-exporter | `prom/node-exporter:v1.7.0` | 9100 | 宿主机 CPU/内存/磁盘/网络 |
| cAdvisor | `gcr.m.daocloud.io/cadvisor/cadvisor:v0.47.2` | 8080 | 容器 CPU/内存/网络 |
| Grafana | `grafana/grafana:10.2.2` | 3000 | 仪表盘与 Explore（默认 admin / admin） |
| Loki | `grafana/loki:2.9.4` | 3100 | 日志聚合存储 |
| Promtail | `grafana/promtail:2.9.4` | 9080（容器内） | Docker 日志采集 |
| cloud-app（自研） | `cloud-observability/cloud-app:1.0.0` | 8000 | 订单演示 API + 自定义指标 + Webhook 告警接收端 + SQLite |
| loadgen（自研） | `cloud-observability/loadgen:1.0.0` | — | 压测器（CPU / HTTP），位于 `testing` profile，按需运行 |

---

## 三、目录结构

```text
cloud-monitoring/
├── docker-compose.yml          # 主编排：8 个常驻服务 + loadgen(testing profile) + 卷/网络
├── .env.example                # Grafana 管理员密码环境变量示例
├── prometheus/
│   ├── prometheus.yml          # 4 个 scrape job、15s 抓取/评估、Alertmanager 地址
│   └── alert.rules.yml         # HighCPUUsage / HighMemoryUsage / InstanceDown
├── alertmanager/alertmanager.yml # 路由 + cloud-app Webhook 接收器 + send_resolved
├── loki/local-config.yaml      # Loki 单机配置（filesystem + schema v12/tsdb）
├── promtail/config.yml         # docker_sd 自动发现、container/job 标签重写
├── grafana/
│   ├── provisioning/datasources/datasources.yml  # Prometheus + Loki 自动供给
│   ├── provisioning/dashboards/dashboards.yml    # 仪表盘文件供给器
│   └── dashboards/            # cloud-monitoring-overview / container-app-monitoring / log-search
├── demo-app/                   # 自研 cloud-app（纯 Python 标准库，无第三方依赖）
│   ├── app.py                  # HTTP API、MetricsRegistry、Webhook 接收、首页
│   ├── schema.sql              # SQLite 表结构（orders / alert_events）
│   ├── Dockerfile              # python:3.11-alpine，非 root 用户 app，HEALTHCHECK
│   └── requirements.txt        # 说明：仅标准库
├── loadgen/                    # 自研 loadgen（CPU 多进程忙循环 / HTTP 多线程压测）
├── scripts/
│   ├── build_dashboards.py     # 生成三块仪表盘 JSON
│   ├── deploy.sh               # 一键构建 + 启动 + 查看状态
│   ├── smoke_test.sh           # 健康检查、targets 摘要与 compose ps
│   ├── run_cpu_stress.sh       # CPU 压测入口
│   ├── run_http_stress.sh      # HTTP 压测入口
│   ├── api_demo.py             # 业务/异常接口的真实 HTTP 演示
│   └── common.sh               # 自动兼容 docker compose / docker-compose
├── tests/                      # unittest：cloud-app 接口测试、配置/纯函数测试
└── docs/
    ├── 测试用例与结果.md        # 验收对照、测试用例、量化结果与证据索引
    ├── 运行记录.md              # 实验时间线、命令、原始数据说明
    ├── test_results.txt         # 单元测试实际输出（11 tests OK）
    ├── screenshots/             # 论文与 README 使用的关键截图
    └── evidence/                # CSV/JSON/日志/SQLite 原始证据
```

---

## 四、快速开始

### 1. 环境要求

- Linux（推荐 Ubuntu 22.04/24.04）或 WSL2，安装 Docker Engine + Docker Compose v2（本实验实际验证环境为 Boot2Docker 19.03.12 + Docker Compose v2.24.6，项目未绑定发行版）。
- 至少 4 GB 内存、4 vCPU、10 GB 可用磁盘；建议能访问 Docker Hub 镜像站（见“常见问题”）。
- 可选：Python 3.9+ 用于运行单元测试和 `scripts/api_demo.py`（容器内已自带 Python，无需在宿主机安装）。

### 2. 一键部署

```bash
cd cloud-monitoring
cp .env.example .env            # 可选；默认 Grafana 管理员 admin/admin（仅实验环境）
bash scripts/deploy.sh          # 等价于：docker compose --profile testing build && docker compose up -d && docker compose ps
```

启动后等待约 15～20 秒让 Grafana、Loki 初始化，然后访问：

| 服务 | 地址 | 说明 |
|---|---|---|
| Grafana | http://localhost:3000 | admin / admin（默认，可在 `.env` 修改密码）；已开启匿名只读 Viewer 便于查看 |
| Prometheus | http://localhost:9090 | Targets、Alerts、Rules、查询 |
| Alertmanager | http://localhost:9093 | 活动告警与静默 |
| cloud-app 首页 | http://localhost:8000 | 订单、告警通知历史、自定义指标入口 |
| Loki API | http://localhost:3100 | `/ready`、`/loki/api/v1/query_range` |

可选幂等检查：

```bash
bash scripts/smoke_test.sh
```

脚本依赖 `curl`；`python3` 仅用于美化打印 targets 摘要，没有也会自动跳过；不会修改数据。

### 3. 业务接口与异常处理演示

```bash
# Linux / macOS / WSL
python3 scripts/api_demo.py --base-url http://localhost:8000
# Windows
python scripts/api_demo.py --base-url http://localhost:8000
```

脚本会实际发送 5 次合法订单创建、查询、慢请求，以及 3 类非法请求，全部返回预期状态码并输出 `ALL PASSED`。运行后打开 Grafana → 容器与应用监控，可以看到 `app_orders_created_total=5`、`app_db_orders_count=10`（如果运行两次）以及请求/延迟直方图变化。

### 4. CPU 压测与告警验证

```bash
# 4 个 worker × 150 秒（与论文实测一致）；也可用 run_cpu_stress.sh 120 等参数
bash scripts/run_cpu_stress.sh 4 150
```

预期：约 30～45 秒后 Grafana 云监控总览的 CPU 曲线升到 100%（越过 40% 预警线、60% 红色告警线）；Prometheus → Alerts 中 `HighCPUUsage` 由 `inactive → pending → firing`；Alertmanager 页面出现活动告警；随后在 http://localhost:8000 的最近告警通知记录中看到 `FIRING`。压测结束约 1 分钟后，规则回到 `inactive`，首页新增 `RESOLVED` 记录。

> 实际实验使用等价的 `docker run -d --name loadgen-cpu --network cloud-observability_monitoring cloud-observability/loadgen:1.0.0 cpu --workers 4 --duration 150`，证据见 `docs/evidence/cpu_experiment/`。脚本中的 `compose run --rm loadgen cpu ...` 使用同一镜像、同一参数。

### 5. HTTP 压测与自定义指标验证

```bash
bash scripts/run_http_stress.sh 8 90 50
# 等价：docker compose --profile testing run --rm loadgen http --url "http://cloud-app:8000/api/slow?ms=50" --concurrency 8 --duration 90
```

预期：loadgen 输出 `SUMMARY {"mode": "http", ..., "total_requests": 12147, "success_requests": 12147, "error_requests": 0, "throughput_rps": 134.73, ...}`；Grafana 容器与应用监控中 `/api/slow` 请求速率最高约 134 req/s、平均响应约 52 ms、cloud-app 与 loadgen-http 的容器 CPU 曲线抬升；`app_requests_total` 总数增量等于 12147。

> 本压测器为课程设计自研的轻量工具，纯 Python 标准库实现，无外部压测软件依赖；客户端统计值与 Prometheus 服务端统计的差异已在论文 4.5 节分析（如直方图分桶导致的 P95 估计）。

### 6. 日志检索

在浏览器打开 Grafana → Explore → 数据源选择 **Loki** → Code 模式输入：

```logql
{job="docker", container="cloud-app"}
```

查看 cloud-app 全部结构化日志；再输入：

```logql
{job="docker", container="cloud-app"} |= "ERROR"
```

可过滤 `level=ERROR` 的错误日志（异常演示产生 order_not_found、invalid_order_payload、invalid_slow_param 等记录）。也可直接打开仪表盘“日志检索（Loki）”，它已包含全部日志与 ERROR 过滤两个面板。

### 7. 停止与清理

```bash
docker compose down          # 停止容器、保留所有命名卷（指标/日志/订单仍在）
docker compose down -v       # 谨慎：会连同命名卷和 SQLite 数据一起删除
```

重新 `docker compose up -d` 后，Grafana 数据源与仪表盘自动恢复，历史数据仍在卷中。

---

## 五、关键配置说明

### 5.1 Prometheus 抓取与告警

- 抓取间隔 `15s`，评估间隔 `15s`，TSDB 保留 `15d`，开启 `--web.enable-lifecycle`。
- 4 个 job：`prometheus`（自监控）、`node-exporter`（宿主机）、`cadvisor`（容器）、`cloud-app`（业务自定义指标）。
- 告警规则（`prometheus/alert.rules.yml`）：

| 告警 | 条件 | for | 级别 |
|---|---|---|---|
| HighCPUUsage | 1 分钟 CPU 使用率 > 60% | 30 s | warning |
| HighMemoryUsage | 内存使用率 > 85% | 1 m | warning |
| InstanceDown | `up == 0` | 30 s | critical |

- `HighCPUUsage` 表达式：`100 - (avg(rate(node_cpu_seconds_total{mode="idle"}[1m])) * 100) > 60`。`for` 是 pending 平滑窗口；告警恢复后状态立即回 inactive，但 1 分钟 rate 窗口会让恢复滞后约半分钟（论文 4.4 节有实测分析）。
- Alertmanager：`group_wait: 5s`、`group_interval: 15s`、`repeat_interval: 30m`、`send_resolved: true`，receiver 为 `cloud-app-webhook` → `http://cloud-app:8000/webhook/alertmanager`。

### 5.2 Grafana 仪表盘与阈值线

三块 JSON 仪表盘位于 `grafana/dashboards/`，由 `scripts/build_dashboards.py` 生成，已随项目提交：

| UID | 标题 | 主要内容 |
|---|---|---|
| `cloud-monitoring-overview` | 云监控总览 | 6 个统计卡（CPU/内存/磁盘/在线目标/Firing 告警/订单数）；CPU、内存、磁盘、网络时序；CPU 阈值线 40%（橙）/60%（红）、内存 70/85、磁盘 75/90 |
| `container-app-monitoring` | 容器与应用监控 | 订单数、请求总数、近 1 分钟平均响应时间、告警通知累计；容器 CPU 使用量 Top 6（核）、内存工作集 Top 6；应用请求速率 Top 5（路径/状态）；平均与 P95 响应时间；业务计数与告警通知计数 |
| `cloud-app-logs` | 日志检索（Loki） | `{job="docker", container="cloud-app"}` 全部日志 + `|= "ERROR"` 关键字过滤 |

说明：
- 磁盘查询排除了 `tmpfs|overlay|squashfs` 与 `/var/lib/docker.*`，只统计 ext4 数据分区。本实验环境 Boot2Docker 的数据分区挂载在 `/mnt/sda1`，普通 Ubuntu 的根分区 `/` 会被正确选中；若指标为 7% 左右通常表示选到了 tmpfs，请检查挂载点标签。
- cAdvisor 的 `container_cpu_usage_seconds_total` 带有 `cpu="cpu00"` 等逐核子序列，按 `name` 聚合后求和得到的单位是“消耗的 CPU 核数”（0～4，4 表示 4 vCPU 全满），不是单核百分比。
- 平均响应时间表达式分母使用 `clamp_min(..., 0.000001)`，无请求时返回 0 而非 NaN；`/metrics` 与 `/healthz` 不计入业务 QPS 与延迟直方图。
- Grafana 的直方图分桶为 0.005/0.01/0.025/0.05/0.1/0.25/0.5/1/2.5 s；在 50 ms 处下一个桶是 100 ms，因此 `histogram_quantile(0.95, ...)` 约 97.5 ms 是分桶边界的上界估计，精确的客户端 P95 以 loadgen SUMMARY 的 67.41 ms 为准（论文 4.5 节已说明）。

### 5.3 日志链路

- Loki 2.9.4 单机、关闭认证、本地 filesystem + TSDB schema v12；日志数据在命名卷 `loki_data`。
- Promtail 2.9.4：`docker_sd_configs` 通过 `/var/run/docker.sock` 自动发现，`refresh_interval: 5s`；relabel 把容器名写入 `container` 标签，`job=docker`；positions 持久化在命名卷 `promtail_positions` 的 `/tmp/promtail/positions.yaml`。
- Promtail 需要读 `/var/lib/docker/containers` 和 `/var/run/docker.sock`，因此 compose 中以只读方式挂载；仅 Linux 主机可使用 Docker 日志采集，Windows 原生 Docker Desktop 的 Linux 容器同样适用。

### 5.4 cloud-app 自研业务服务

仅使用 Python 3.11 标准库（`http.server.ThreadingHTTPServer`、`sqlite3`、`threading` 等），无第三方依赖，离线可构建。核心文件：

- `demo-app/app.py`：`MetricsRegistry` 线程安全指标注册表（计数器 / gauge / histogram），`Handler` 提供业务 API、`/metrics`、告警 Webhook 接收与首页，`Server/main` 启动入口。
- `demo-app/schema.sql`：`orders`（订单）与 `alert_events`（告警通知事件）两张表 + 索引；SQLite WAL 模式。
- HTTP 接口：`GET /healthz`、`GET /metrics`、`GET /api/orders`、`POST /api/orders`（JSON `{"item": "...", "quantity": 1..99}`，201）、`GET /api/orders/<id>`（不存在 404 并记录 ERROR）、`GET /api/slow?ms=N`（0–3000 ms sleep，用于压测）、`GET /api/alerts`、`POST /webhook/alertmanager`、`GET /`（状态首页）。
- 自定义指标：`app_info`、`app_inflight_requests`、`app_requests_total{method,path,status}`、`app_request_duration_seconds`（histogram）、`app_orders_created_total`、`app_alert_notifications_total{alertname,status}`、`app_db_orders_count`、`app_alert_events_count`。
- 安全与健壮性：非 root 的 `app` 用户运行；请求体 64 KiB 上限；参数校验（item 非空≤80 字符、quantity 1–99 整数且拒绝 bool、ms 合法整数）；路径归一化控制标签基数；异常统一返回 500 并记录 ERROR 日志；`Dockerfile` 内置 `HEALTHCHECK`。
- 数据库文件由命名卷 `app_data` 持久化；实际运行导出的 `orders.db`、SQL 与 CSV 见 `docs/evidence/database/`。

### 5.5 loadgen 压测器

- `cpu` 模式：`multiprocessing` 启动多个纯整数忙循环子进程，每个占满 1 个 CPU 核，`--duration` 秒后回收；输出 SUMMARY。
- `http` 模式：`threading` 启动 `--concurrency` 个线程，用 `urllib` 持续请求 `--url`，统计成功/错误、吞吐量与 P50/P95/P99；输出 SUMMARY JSON。
- 位于 `profiles: ["testing"]`，默认 `docker compose up -d` 不启动；实验结束后容器退出，不占常驻资源。

---

## 六、测试与验证

### 6.1 自动化测试

```bash
cd cloud-monitoring
python -m unittest discover -s tests -v
```

测试使用临时 SQLite 数据库与随机端口，不会影响运行中的服务。实际结果（`docs/test_results.txt`）：**Ran 11 tests ... OK**。覆盖：

- `tests/test_demo_app.py`：健康检查、首页、订单创建/查询/持久化到 SQLite、非法参数与非法 JSON、未知路由、自定义指标文本格式（含直方图桶单调、/metrics 不污染 inflight、业务路径标签）、告警 Webhook firing/resolved 入库与计数、非法 Webhook 拒绝。
- `tests/test_helpers.py`：loadgen 分位数、Prometheus 配置 job/规则/阈值文本、3 块仪表盘 JSON 结构与阈值线、Compose 服务/卷/testing profile/无 latest 标签、SQLite schema。

### 6.2 实际运行验证

完整测试用例与实际结果见 [docs/测试用例与结果.md](docs/测试用例与结果.md)。摘要：

| 编号 | 场景 | 结果 |
|---|---|---|
| TC-01 | 部署 8 个核心容器 | 全部 Up，5 个 healthy |
| TC-02 | Prometheus targets | 4/4 UP |
| TC-03/04 | API 合法请求 + 自定义指标 | 15 项检查 ALL PASSED，指标被抓取 |
| TC-05 | 非法输入/不存在订单/非法延迟 | 400/404/400，ERROR 日志可检索 |
| TC-06 | SQLite 持久化 | 重建 cloud-app 后订单不丢 |
| TC-07 | CPU 压测告警闭环 | 5.98%→100%→约5%；pending→firing→inactive；firing/resolved 通知均入库 |
| TC-08 | HTTP 压测指标 | 12147 请求 0 错误，134.73 req/s，平均59.35ms，P95 67.41ms |
| TC-09 | Loki 日志检索 | 返回 6 条 ERROR 日志，全部日志可检索 |

### 6.3 证据索引

- 截图：`docs/screenshots/`（README 与论文使用的全部图）
- CPU 实验原始数据：`docs/evidence/cpu_experiment/cpu-test-polling.csv`、`cpu-test-series.csv`、`cpu-test-meta.json`、`app-alerts-final.json`、`loadgen-cpu.log`
- HTTP 实验原始数据：`docs/evidence/http_experiment/http-test-polling.csv`、`http-test-series.csv`、`http-test-meta.json`、`loadgen-http.log`
- 环境与容器状态原始输出：`docs/evidence/terminal/environment-and-compose-ps.txt`
- 数据库导出：`docs/evidence/database/orders.db`、`orders_dump.sql`、`orders_export.csv`、`alert_events_export.csv`
- 日志原始查询结果：`docs/evidence/logs_experiment/loki-cloud-app-all.json`、`loki-cloud-app-error.json`
- 单元测试输出：`docs/test_results.txt`
- 运行记录（时间线/命令/结果解释）：[docs/运行记录.md](docs/运行记录.md)

> 说明：实际实验环境为 Windows 11 + VirtualBox 5.2.44 + Boot2Docker 19.03.12（Tiny Core Linux，内核 4.19.130）+ Docker 19.03.12 + Compose v2.24.6，4 vCPU / 3944 MiB 内存。课程指导书推荐 Ubuntu + Docker 29.7.1；本项目仅依赖标准 Docker/Compose 接口，未绑定发行版，在较新的 Ubuntu 上同样可按本 README 部署。由于实验网络直连 Docker Hub/gcr.io 超时，本机配置了 `registry-mirrors`（`docker.m.daocloud.io`、`docker.1ms.run`）并显式拉取镜像后本地打标；换到网络正常的机器无需这一步。

---

## 七、常见问题

1. **Prometheus Targets 中某目标 DOWN**  
   确认对应容器正在运行（`docker compose ps`），并检查 prometheus.yml 中目标的容器内地址是否为服务名（`node-exporter:9100`、`cadvisor:8080`、`cloud-app:8000`，不能用 localhost）。`curl http://localhost:9100/metrics` 可从宿主机侧验证 exporter 自身。

2. **Grafana 数据源测试失败**  
   数据源 URL 必须使用容器网络内的服务名：`http://prometheus:9090`、`http://loki:3100`，不能用 localhost。项目已通过 provisioning 自动配置，正常无需手工添加；若手工改过，请恢复 `grafana/provisioning/` 下的文件并重启 grafana。

3. **HighCPUUsage 一直 inactive**  
   先确认压测确实在跑（`docker ps` 看 `loadgen`/CPU worker 是否运行；`docker stats`），再在 Prometheus Graph 里直接查询 CPU 表达式是否有数据。若改过 `alert.rules.yml`，需重启或重载 Prometheus（`docker compose restart prometheus`，或开启 lifecycle 后 `POST /-/reload`）。本实验的阈值 60%、持续 30 s；因为用 1 分钟 rate，需要持续一段时间才升到高位，停止后也会约半分钟才回落。

4. **Grafana 查不到 Loki 日志**  
   检查 `docker logs promtail` 是否有 added Docker target；`curl http://localhost:3100/ready` 应为 ready；日志查询必须带标签：`{job="docker"}` 或 `{job="docker", container="cloud-app"}`。Promtail 只采集启动后有日志写出的容器，如果 Loki 刚启动为空，可重启某个容器或调用业务 API 产生日志后再查。注意本实验的 Promtail 位置文件在命名卷 `promtail_positions`，如需从头采集可重建该卷。

5. **Docker Hub 镜像拉取超时 / cAdvisor 拉不下来**  
   在 `/etc/docker/daemon.json` 配置可用的 `registry-mirrors` 并重启 Docker；cAdvisor 按指导书使用 `gcr.m.daocloud.io/cadvisor/cadvisor:v0.47.2`。项目固定镜像版本，不依赖 latest。

6. **磁盘面板数值异常（显示 tmpfs 的 7%）**  
   `node_filesystem_avail_bytes{mountpoint="/"}` 在 Boot2Docker 下指向 tmpfs；本项目的仪表盘已按 `fstype!~"tmpfs|overlay|squashfs"` 与 `mountpoint!~"/var/lib/docker.*"` 过滤，若自行改动查询请保留该过滤，普通 Ubuntu 则取到 `/` ext4 分区。

7. **默认口令与匿名访问**  
   为课程实验和截图的便利，Grafana 默认 `admin/admin` 且 `GF_AUTH_ANONYMOUS_ENABLED=true`（Viewer）。生产部署务必在 `.env` 修改 `GRAFANA_ADMIN_PASSWORD`、关闭匿名访问、限制 3000/9090/9093/8000 等端口暴露并启用 HTTPS。

8. **Windows 原生 Docker Desktop**  
   cAdvisor/node-exporter 看到的是 Linux 虚拟机的指标，不是 Windows 宿主；容器日志路径挂载在 Docker Desktop 的 Linux VM 中也同样工作。若要监控 Windows 宿主机本身，需要改用 Windows exporter 并调整挂载。

---

## 八、提交与学术说明

- 本仓库为课程设计项目源码与证据，论文正文见随附课程论文文件，按广州商学院《课程论文模板和基本规范》排版。
- 项目为独立完成：需求分析、架构与配置、自研 cloud-app/loadgen、部署、测试、截图与论文撰写。
- 所有截图、CSV、SQLite 数据均来自本机实际运行，未使用模拟数据；实验时间为 2026-12-24（北京时间）。
- 本仓库不包含任何真实账号密码或个人敏感信息；Grafana 默认 admin/admin 仅为实验环境配置示例。
