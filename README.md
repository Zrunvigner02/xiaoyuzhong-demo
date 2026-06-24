<<<<<<< HEAD
# xiaoyuzhong-demo
爬取88种小语种文本语料，以供模型训练的爬虫程序，基于vibe coding的demo程序
=======
# 多语种低资源语料爬取与清洗工程

说明：该项目包含三大模块：爬虫（src/crawler）、数据清洗（src/cleaner）和交互应用（src/app）。

快速开始：

1. 安装依赖

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

2. 运行 Streamlit UI（交互筛选与打包下载）

```bash
streamlit run src/app/streamlit_app.py
```

3. 启动爬虫示例

```bash
python -m scripts.run_pipeline
```

提示：示例 `config/seeds.json` 包含演示用的 `example_seeds`。爬虫会把原始提取文本保存到 `data/raw/`，清洗后的 JSON 请放到 `data/cleaned/`（或使用 Streamlit 侧栏上传），格式参见 `data/cleaned/example.json`。

数据库与完整流水线
-----------------

1. 在 `config/db.json` 中填入你的 MySQL 连接信息（主机/端口/用户名/密码/数据库名）。
2. 安装依赖并运行 pipeline（会自动创建数据库表结构）：

```bash
pip install -r requirements.txt
python scripts/run_pipeline.py
```

运行后，清洗后的文档段落会被存入 MySQL 的 `documents` 与 `paragraphs` 表中，`documents.lang` 字段使用类似 `ace_Latn` 的语种标识。

注意：当前 `config/seeds_by_lang.json` 只包含占位种子。请替换为针对每个目标语种的高质量站点种子，并遵守目标站点的 `robots.txt` 与使用政策。

使用 Scrapy 生产级爬虫（推荐）
---------------------------------

已为大规模稳定爬取提供 Scrapy 项目模版，位于 `scrapy_project/`。推荐在生产环境使用 Scrapy + scrapy-redis（需要 Redis 服务），因为 Scrapy 提供成熟的并发、下载中间件、重试与扩展机制。

快速开始（Scrapy）:

1. 安装依赖并确保 Redis 可用：

```bash
pip install -r requirements.txt
# 启动 redis（平台相关）
redis-server
```

2. 运行 spider（按语种）：

```bash
cd scrapy_project
scrapy crawl multilang -a lang=ace_Latn
```

3. Scrapy pipeline 会调用现有的清洗与 MySQL 写入逻辑（`config/db.json` 填好连接信息）。

如果你同意，我现在会把 Scrapy 项目进一步完善（添加 scrapy-redis 调度、去重、日志、更多 spider 示例与中间件），并演示如何在服务器上以可扩展方式运行它（supervisor/systemd + Redis + Scrapy）。

分布式爬取与部署指南（Scrapy + scrapy-redis）
------------------------------------------------

1) 启用 scrapy-redis

- 在 `scrapy_project/scrapy_project/settings.py` 中已将 `SCHEDULER`、`DUPEFILTER_CLASS` 与 `SCHEDULER_PERSIST` 指向 `scrapy_redis`，并读取 `REDIS_URL`（可通过环境变量覆盖）。

2) 运行 Redis

```bash
# 在本地或服务器上启动 redis
redis-server --daemonize yes
```

3) 启动 Crawl 生产示例（单机）

```bash
cd scrapy_project
# 将种子推入 redis 队列（示例）
python -c "from scrapy_redis import connection; r=connection.from_settings({'REDIS_URL':'redis://127.0.0.1:6379'}); r.rpush('scrapy:start_urls', 'https://example.org')"
scrapy crawl multilang -a lang=ace_Arab
```

4) 代理池与 IP 轮换

- 将代理列表放入 `config/crawler.json` 的 `proxies` 字段，或在环境变量 `PROXY_LIST` 中设置逗号分隔代理。中间件将自动从 `settings.PROXY_LIST` 读取并在请求时使用。
- 生产环境建议使用商业旋转代理服务（每秒连接数和并发限制更易控制），或者使用自建代理池 + 健康检查脚本来替换不可用代理。

5) 部署示例（systemd）

创建 `/etc/systemd/system/scrapy-worker.service`：

```ini
[Unit]
Description=Scrapy worker
After=network.target redis.service

[Service]
Type=simple
User=ubuntu
WorkingDirectory=/path/to/your/project/scrapy_project
Environment=REDIS_URL=redis://127.0.0.1:6379
ExecStart=/usr/bin/env bash -lc 'scrapy crawl multilang -a lang=ace_Arab'
Restart=always

[Install]
WantedBy=multi-user.target
```

然后启用并启动：

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now scrapy-worker
```

6) 法律与合规性提醒

- 在扩展到“全网”或跨国爬取前请评估目标站点的 `robots.txt`、服务条款与当地法律。未经授权的大规模抓取可能导致法律风险、IP 被封或账号被追究责任。

如果需要，我可以：
- 自动把 `config/seeds_by_lang.json` 中的种子批量推入 Redis 启动队列的脚本；
- 添加代理池健康检查脚本和示例 systemd/unit 文件；
- 或者直接为你生成一套 production-ready 的 docker-compose（包含 Redis、proxy-manager、多个 Scrapy worker）。

我已实现并添加了以下文件/脚本：

- `docker-compose.yml`：快速启动 `redis` 与一个示例 `scrapy-worker` 容器（使用 `scrapy_project/docker/Dockerfile` 构建）。
- `scrapy_project/docker/Dockerfile`：用于构建 Scrapy worker 镜像并安装 `requirements.txt`。
- `scripts/push_seeds_to_redis.py`：将 `config/seeds_by_lang.json` 的种子推入 Redis（默认推入 `scrapy:start_urls`）。
- `scripts/start_workers.sh`：Linux/macOS 下启动多个 Scrapy worker 的示例脚本。
- `scripts/start_workers.ps1`：Windows PowerShell 下启动 worker 的示例脚本。
- `scripts/proxy_healthcheck.py`：对 `config/crawler.json` 的 `proxies` 或 `PROXY_LIST` 环境变量中的代理进行连通性检测并列出可用代理。

示例：在本地用 docker-compose 启动：

```bash
docker-compose up --build -d
# 推送种子
python scripts/push_seeds_to_redis.py
# 查看可用代理
python scripts/proxy_healthcheck.py
```

示例：在本地不使用 Docker，启动 3 个 worker（Windows PowerShell）：

```powershell
.
python scripts/push_seeds_to_redis.py
.\scripts\start_workers.ps1 -Lang ace_Arab -Workers 3 -RedisUrl redis://127.0.0.1:6379
```

注意：在生产环境请使用进程管理（systemd/supervisor/docker swarm/kubernetes）部署多个 worker，并使用商业代理池或自建代理管理器以提高稳定性与合法合规性。
>>>>>>> fd9acdc (Initial commit)
