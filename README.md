# SmartVoyage

SmartVoyage 是一个基于 **A2A（Agent-to-Agent）** 与 **MCP（Model Context Protocol）** 的旅行智能助手。用户可以用自然语言查询天气、火车票、航班、演唱会、租车、旅行保险和旅游团，由主助手识别意图并协调三个领域 Agent 完成任务。

> 本项目用于学习与演示。当前预订接口只返回模拟成功信息，不会真实出票、扣款或修改库存。

## 1. 项目介绍

SmartVoyage 把分散的旅行服务组织成一套多 Agent 系统：

- 主助手理解用户问题，识别意图，结合对话历史改写查询，并完成路由或任务规划。
- 天气、票务、行程三个 A2A Agent 分别负责一个业务领域。
- 三个 MCP Server 把 SQL、第三方 API 和向量检索封装成 Agent 可调用的工具。
- FastAPI 提供聊天网页、普通接口、SSE 流式接口和记忆管理接口。
- MySQL 保存业务数据与对话记忆，Milvus 保存旅游团向量。
- 项目支持本机七进程一键启动，也支持 Docker Compose 启动完整应用与依赖服务。

## 2. 技术栈

| 分类 | 技术 | 用途 |
|---|---|---|
| 语言 | Python 3.12 | 后端、Agent、MCP 和工具脚本 |
| Web | FastAPI、Uvicorn、Pydantic | REST API、SSE、静态页面、请求模型 |
| Agent 协议 | python-a2a 0.5.5 | A2A Server、A2A Client、FastMCP、工具转换 |
| LLM 编排 | LangChain 0.3.30、langchain-openai | 意图识别、查询改写、工具 Agent、结果总结 |
| 对话模型 | OpenAI-compatible API | 默认 DeepSeek 兼容地址，可用环境变量替换 |
| Embedding | DashScope text-embedding-v3 | 生成 1024 维旅游团向量 |
| 关系数据库 | MySQL 8.x、mysql-connector-python | 业务数据、偏好、历史、短期记忆 |
| 向量数据库 | Milvus、PyMilvus | `tour_groups` 语义检索 |
| 前端 | 原生 HTML、CSS、JavaScript | `static/index.html` 单页聊天界面 |
| 配置 | python-dotenv | 读取 `.env` 与真实环境变量 |
| 测试 | unittest、GitHub Actions | 离线单测、可选集成测试 |
| 部署 | Docker、Docker Compose | 应用镜像、依赖服务、健康检查、数据卷 |

## 3. 系统架构图

```mermaid
flowchart TB
    subgraph Client["用户侧"]
        Browser["浏览器聊天页面"]
    end

    subgraph App["SmartVoyage 应用层"]
        API["FastAPI 主 API<br/>端口 8080"]
        Orchestrator["主助手<br/>意图识别 / 查询改写 / 路由 / 总结"]
        subgraph A2A["A2A 领域 Agent"]
            WA["WeatherQueryAssistant<br/>端口 5005"]
            TA["TicketAssistant<br/>端口 5006"]
            PA["TripAssistant<br/>端口 5007"]
        end
        subgraph MCP["MCP 工具服务"]
            WM["天气 MCP<br/>端口 8002"]
            TM["票务 MCP<br/>端口 8001"]
            PM["行程 MCP<br/>端口 8003"]
        end
    end

    subgraph Data["数据与基础设施"]
        DB[("MySQL<br/>travel_rag")]
        MV[("Milvus<br/>tour_groups")]
        ETCD[("etcd")]
        MINIO[("MinIO")]
    end

    subgraph External["外部服务"]
        LLM["OpenAI-compatible LLM"]
        EMB["DashScope Embedding"]
        QW["和风天气 API"]
    end

    Browser -->|"HTTP / SSE"| API
    API --> Orchestrator
    Orchestrator -->|"A2A"| WA
    Orchestrator -->|"A2A"| TA
    Orchestrator -->|"A2A"| PA
    WA -->|"MCP Tool"| WM
    TA -->|"MCP Tool"| TM
    PA -->|"MCP Tool"| PM
    Orchestrator --> LLM
    WA --> LLM
    TA --> LLM
    PA --> LLM
    WM -->|"db 模式"| DB
    TM -->|"SQL"| DB
    PM -->|"SQL"| DB
    API -->|"记忆与偏好"| DB
    PM -->|"向量检索"| MV
    MV --- ETCD
    MV --- MINIO
    PM --> EMB
    WM -->|"api 模式"| QW
```

一次典型请求的处理过程：

1. 浏览器调用 `POST /api/chat/stream`，FastAPI 把问题交给主助手。
2. 主助手保存用户消息，调用 LLM 识别意图，并结合短期记忆和偏好改写查询。
3. 简单任务直接路由；复杂任务先规划，再按依赖执行。
4. 主助手通过 A2A 把子任务交给天气、票务或行程 Agent。
5. 领域 Agent 通过 LangChain 工具调用访问对应 MCP Server。
6. MCP Server 查询 MySQL、Milvus 或外部 API，返回结构化结果。
7. 领域 Agent 与主助手整理结果，通过 SSE 返回网页并更新记忆。

**部署形态**

- 本机模式下，`start_all.py` 启动七个独立 Python 进程。
- Docker 模式下，一个 `app` 容器内仍由 `start_all.py` 管理七个程序；MySQL、Milvus、etcd、MinIO 分别运行在独立容器。
- 只有主 API 的 `8080` 默认发布到宿主机，其他服务在内部通信。

## 4. 核心功能介绍

### 4.1 主助手与对话编排

[core/chat_service.py](core/chat_service.py) 负责：

- **意图识别**：模型返回 JSON，包含 `intents`、`user_queries`、`follow_up_message`。
- **查询改写**：结合对话历史，把“20 号租车，21 号还”等简短表达补充成明确查询。
- **路由与规划**：简单任务直接执行；多意图、依赖步骤或预订任务进入规划流程。
- **结果总结**：整理天气、票务等领域结果，生成面向用户的回答。
- **记忆**：读取近期对话、偏好和任务上下文，回答后写回消息。

### 4.2 天气助手

天气 A2A 调用天气 MCP，支持两种数据源：

- `QWEATHER_SOURCE=api`：调用和风天气 API。
- `QWEATHER_SOURCE=db`：查询 MySQL `weather_data` 表。

### 4.3 票务助手

| 工具 | 功能 |
|---|---|
| `query_train` | 按出发城市、到达城市、日期、可选席别查询火车票 |
| `query_flight` | 按出发城市、到达城市、日期、可选舱位查询航班 |
| `query_concert` | 按城市、艺人、日期、可选票档查询演唱会 |
| `order_train` / `order_flight` / `order_concert` | 模拟预订并返回成功文案 |

票务查询会过滤日期、路线、艺人等条件；预订工具不会写入订单或扣减库存。

### 4.4 行程管家

| 工具 | 功能 |
|---|---|
| `query_car_rental` | 按取车城市、还车城市、取车日期、车型查询租车 |
| `query_tour_group` | 将自然语言转为向量，在 Milvus 中检索旅游团 |
| `query_insurance` | 按保险类型筛选产品，不传类型时返回全部 |
| `order_car_rental` / `order_tour_group` / `order_insurance` | 模拟预订 |

租车数据库只有 `pickup_date`、日租金与取车日库存，没有还车日期，不能按多日租期校验库存。租车问题应明确“按取车日查询”。

旅游团使用 DashScope Embedding 生成向量并存入 `tour_groups`。集合需要手动初始化，空集合或 Milvus 异常时应返回无数据，而不是编造产品。

### 4.5 记忆与数据持久化

| MySQL 表 | 用途 |
|---|---|
| `short_term_messages` | 最近 10 条短期消息，约 5 轮对话 |
| `user_profiles` | 用户偏好键值，可通过偏好接口更新 |
| `query_history` | 按意图保存的查询实体历史 |

业务演示数据集中在 **2027-01-20**，包括火车票、航班、演唱会、租车、保险和天气。天气表还包括北京、成都的 30 天预报。

### 4.6 网页与 API

| 方法 | 路径 | 说明 |
|---|---|---|
| `GET` | `/` | 返回聊天首页 |
| `POST` | `/api/chat` | 普通 JSON 对话 |
| `POST` | `/api/chat/stream` | SSE 流式对话，结束发送 `[DONE]` |
| `GET` | `/api/agents` | 返回三个 A2A Agent 的状态和技能 |
| `GET` | `/api/memory` | 返回短期记忆、偏好、任务上下文和实体历史 |
| `POST` | `/api/memory/clear` | 清空记忆 |
| `POST` | `/api/memory/profile` | 更新用户偏好 |

## 5. 项目目录结构

```text
SmartVoyage/
├── api_server.py                  # FastAPI、SSE、静态页面、记忆接口
├── config.py                      # .env / 环境变量配置中心
├── start_all.py                   # 本机七程序启动、端口等待、统一清理
├── requirements.txt               # Python 依赖
├── Dockerfile                     # 应用容器镜像
├── compose.yaml                   # app、MySQL、Milvus、etcd、MinIO
├── .dockerignore                  # Docker 构建上下文排除项
├── .env.example                   # 配置模板，不含真实密钥
├── .gitignore                     # 忽略密钥、日志、缓存、IDE 文件
├── README.md
├── core/
│   ├── chat_service.py            # 意图、规划、Agent 路由、总结、记忆协调
│   ├── memory.py                  # 短期对话、偏好、实体历史、MySQL 持久化
│   ├── main_prompts.py            # 意图、规划、总结、景点推荐提示词
│   └── create_logger.py           # 控制台与文件日志
├── a2a_server/
│   ├── weather_server.py          # 天气 Agent，端口 5005
│   ├── ticket_server.py           # 票务 Agent，端口 5006
│   └── trip_server.py             # 行程 Agent，端口 5007
├── mcp_server/
│   ├── mcp_weather_server.py      # 天气 MCP，端口 8002
│   ├── mcp_ticket_server.py       # 票务 MCP，端口 8001
│   └── mcp_trip_server.py         # 行程 MCP，端口 8003
├── utils/
│   └── format.py                  # 日期、时间、Decimal JSON 编码
├── static/
│   └── index.html                 # 单页聊天界面
├── database/
│   ├── schema.sql                 # 非破坏性建库建表
│   └── seed.sql                   # 演示数据，不幂等
├── scripts/
│   ├── init_milvus.py             # 删除重建 tour_groups 并向量化
│   ├── ingest_weather.py          # 天气采集、入库、定时更新
│   └── check_weather_api.py       # 和风天气连通性检查
├── tests/
│   ├── unit/test_format.py        # 离线单元测试
│   └── integration/
│       ├── test_mcp_servers.py    # MySQL/Milvus 相关集成测试
│       └── test_a2a_servers.py    # 真实模型和七服务端到端测试
└── .github/workflows/tests.yml    # CI 离线单元测试
```

`.env`、`logs/`、`.venv/`、`__pycache__/`、`.idea/` 均被忽略，不应提交到 Git。

## 6. 环境配置

### 6.1 环境要求

| 组件 | 要求 |
|---|---|
| Python | 推荐 3.12 |
| MySQL | 8.x，本地默认 `127.0.0.1:3306` |
| Milvus | 2.4+，Compose 使用 2.5.4 |
| 对话模型 | OpenAI-compatible API Key |
| Embedding | DashScope API Key，旅游团 RAG 使用 |
| 天气 | 和风天气 API Key，`api` 模式使用 |
| Docker | Docker Desktop 或 Docker Engine + Compose v2 |

### 6.2 创建 `.env`

```powershell
Copy-Item .env.example .env
```

Linux/macOS 使用 `cp .env.example .env`。`config.py` 用 `python-dotenv` 加载项目根目录 `.env`，真实环境变量优先。不要提交真实 `.env`。

### 6.3 环境变量说明

**对话模型**

| 变量 | 默认值 | 说明 |
|---|---|---|
| `LLM_API_KEY` | 无 | 必填，对话模型 Key |
| `LLM_BASE_URL` | `https://api.deepseek.com` | OpenAI-compatible 服务地址 |
| `LLM_MODEL` | `deepseek-flash` | 模型名 |
| `LLM_TEMPERATURE` | `0.1` | 温度 |

**Embedding 与 Milvus**

| 变量 | 默认值 | 说明 |
|---|---|---|
| `EMBEDDING_API_KEY` | 回退到 `LLM_API_KEY` | 向量化 Key |
| `EMBEDDING_URL` | DashScope compatible embeddings 地址 | 向量接口 |
| `EMBEDDING_MODEL` | `text-embedding-v3` | Embedding 模型 |
| `EMBEDDING_DIM` | `1024` | 向量维度 |
| `MILVUS_HOST` / `MILVUS_PORT` | `localhost` / `19530` | Milvus 地址 |
| `MILVUS_COLLECTION` | `tour_groups` | 集合名 |

**MySQL**

| 变量 | 默认值 | 说明 |
|---|---|---|
| `MYSQL_HOST` / `MYSQL_PORT` | `localhost` / `3306` | 数据库地址 |
| `MYSQL_USER` | `root` | 本地账号；模板使用最小权限示例账号 |
| `MYSQL_PASSWORD` | 空 | 必填，数据库密码 |
| `MYSQL_DATABASE` | `travel_rag` | 数据库名 |
| `MYSQL_POOL_NAME` | `smartvoyage_weather_pool` | 天气连接池名 |
| `MYSQL_POOL_SIZE` | `5` | 连接池大小 |
| `MYSQL_POOL_RESET_SESSION` | `true` | 归还连接时重置会话 |
| `MYSQL_POOL_GET_TIMEOUT` | `5` | 获取连接超时秒数 |

**天气、API 与日志**

| 变量 | 默认值 | 说明 |
|---|---|---|
| `QWEATHER_SOURCE` | `api` | `api` 调用和风，`db` 查询天气表 |
| `QWEATHER_API_KEY` | 空 | `api` 模式必填 |
| `QWEATHER_API_HOST` | `devapi.qweather.com` | 城市查询主机，可用账号专属主机 |
| `QWEATHER_BASE_URL` | 由主机拼接 30 天天气地址 | 预报接口 |
| `WEATHER_TIMEZONE` / `WEATHER_SCHEDULE_TIME` | `Asia/Shanghai` / `01:00` | 天气采集时区与时间 |
| `API_HOST` / `API_PORT` | `127.0.0.1` / `8080` | 主 API 监听地址；容器中由 Compose 覆盖 |
| `LOG_LEVEL` | `INFO` | 配置中的日志级别 |

**Docker 内部与镜像变量**

| 变量 | 默认/要求 | 说明 |
|---|---|---|
| `MINIO_ROOT_USER` / `MINIO_ROOT_PASSWORD` | Docker 必填 | MinIO 内部账号，密码至少 8 位 |
| `PYTHON_IMAGE` | `python:3.12-slim-bookworm` | 应用基础镜像 |
| `MYSQL_IMAGE` | `mysql:8.4` | MySQL 镜像 |
| `MILVUS_IMAGE` | `milvusdb/milvus:v2.5.4` | Milvus 镜像 |
| `ETCD_IMAGE` | `quay.io/coreos/etcd:v3.5.5` | etcd 镜像 |
| `MINIO_IMAGE` | `pgsty/minio` 固定摘要 | MinIO 兼容镜像 |
| `PIP_INDEX_URL` | 清华 PyPI 镜像 | Docker 构建包源 |
| `APP_BIND_ADDRESS` / `APP_HOST_PORT` | `127.0.0.1` / `8080` | 网站宿主机映射 |

旧变量 `DASHSCOPE_API_KEY` 仍兼容，新配置建议使用明确的 `LLM_API_KEY` 和 `EMBEDDING_API_KEY`。

## 7. 本地运行教程

本地模式要求 MySQL、Milvus 可被电脑访问，七个业务端口没有被占用。

### 7.1 安装依赖

Windows PowerShell：

```powershell
cd D:\AgentProject\SmartVoyage
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Linux/macOS：

```bash
cd SmartVoyage
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 7.2 初始化 MySQL

启动 MySQL 并确认 `.env` 配置正确，然后在项目根目录执行：

```powershell
mysql -h 127.0.0.1 -P 3306 -u root -p < database\schema.sql
mysql -h 127.0.0.1 -P 3306 -u root -p travel_rag < database\seed.sql
```

若使用其他账号、主机或端口，替换命令参数。

- `database/schema.sql` 使用 `CREATE ... IF NOT EXISTS`，不会删除已有表。
- `database/seed.sql` 只适合首次写入演示数据，重复执行可能产生重复记录。

### 7.3 初始化旅游团向量数据

```powershell
python scripts\init_milvus.py
```

脚本会**删除并重建** `tour_groups`，并逐条调用 Embedding API，可能产生接口费用。执行前确认 Milvus、Key 和网络可用。不测试旅游团功能时可跳过。

### 7.4 检查并启动

```powershell
python start_all.py --check
python start_all.py --open-browser
```

启动顺序为票务 MCP、天气 MCP、行程 MCP、票务 A2A、天气 A2A、行程 A2A、主 API。每个端口就绪后才启动下一项，首次通常约一分钟。看到 `[全部就绪]` 后访问：

```text
http://127.0.0.1:8080
```

按 `Ctrl+C` 统一停止七个子进程；任一服务提前退出时启动器也会清理其余进程并显示带标签日志。

可用参数：

```text
python start_all.py --python "D:\path\to\python.exe"
python start_all.py --project-root "D:\path\to\SmartVoyage"
python start_all.py --startup-timeout 120
```

### 7.5 本地服务端口

| 服务 | 地址 |
|---|---|
| 票务 MCP | `http://127.0.0.1:8001` |
| 天气 MCP | `http://127.0.0.1:8002` |
| 行程 MCP | `http://127.0.0.1:8003` |
| 天气 A2A | `http://127.0.0.1:5005` |
| 票务 A2A | `http://127.0.0.1:5006` |
| 行程 A2A | `http://127.0.0.1:5007` |
| 主 API 与网页 | `http://127.0.0.1:8080` |
| MySQL / Milvus | `3306` / `19530` |

### 7.6 测试

离线单元测试不需要网络、数据库或 Key：

```powershell
python -m unittest discover -s tests\unit -v
```

MySQL 集成测试：

```powershell
$env:RUN_INTEGRATION_TESTS = "1"
python -m unittest tests.integration.test_mcp_servers -v
```

A2A 端到端测试会调用真实模型，需要七个服务已启动：

```powershell
$env:RUN_INTEGRATION_TESTS = "1"
python -m unittest tests.integration.test_a2a_servers -v
```

集成测试默认跳过；GitHub Actions 只运行离线单测。

## 8. Docker 部署教程

Compose 管理五个容器：

| 容器 | 镜像/构建 | 作用 |
|---|---|---|
| `app` | 本地 `Dockerfile`，`smartvoyage:local` | 一个容器内由 `start_all.py` 管理七个程序 |
| `mysql` | MySQL 8.4 | `travel_rag`，首次启动自动导入 SQL |
| `milvus` | Milvus 2.5.4 standalone | 向量数据库 |
| `etcd` | etcd v3.5.5 | Milvus 元数据 |
| `minio` | 固定兼容镜像 | Milvus 对象存储 |

### 8.1 前置条件

- 安装并启动 Docker Desktop，或 Linux 的 Docker Engine + Compose v2。
- 建议至少 4 GB 可用内存和 6 GB 磁盘。
- 项目根目录已有 `.env`，包含模型 Key、Embedding Key、MySQL 密码。
- 首次构建需要访问容器镜像仓库与 Python 包源。

### 8.2 Docker 环境变量

Compose 读取同目录 `.env`，并自动覆盖以下连接参数，不需要把本机地址改成容器名：

```yaml
MYSQL_HOST: mysql
MYSQL_PORT: "3306"
MILVUS_HOST: milvus
MILVUS_PORT: "19530"
API_HOST: 0.0.0.0
API_PORT: "8080"
```

本地 `.env` 还需 MinIO 内部账号，Milvus 使用相同凭据：

```dotenv
MINIO_ROOT_USER=smartvoyage
MINIO_ROOT_PASSWORD=请替换为至少8位的随机密码
```

如果镜像或包源访问缓慢，在本地 `.env` 覆盖：

```dotenv
PYTHON_IMAGE=你的镜像源/python:3.12-slim-bookworm
MYSQL_IMAGE=你的镜像源/mysql:8.4
MILVUS_IMAGE=你的镜像源/milvusdb/milvus:v2.5.4
ETCD_IMAGE=你的镜像源/coreos/etcd:v3.5.5
MINIO_IMAGE=你的镜像源/minio:latest
PIP_INDEX_URL=https://你的包源/simple
```

镜像地址必须是当前网络实际可访问的地址。

### 8.3 构建并启动

```powershell
cd D:\AgentProject\SmartVoyage
docker compose config
docker compose up -d --build
docker compose ps
```

首次过程：

1. 拉取或复用 MySQL、Milvus、etcd、MinIO、Python 基础镜像。
2. 安装 `requirements.txt`，创建非 root 用户 `smartvoyage`。
3. 空的 MySQL 数据卷首次启动时自动导入 `schema.sql` 与 `seed.sql`。
4. 等待 etcd、MinIO、MySQL、Milvus 健康。
5. 启动 `app`，容器内部依次拉起七个程序。
6. `app` 健康检查访问容器内 `http://127.0.0.1:8080/`，通过后显示 `healthy`。

打开网站：`http://127.0.0.1:8080`。

默认只绑定宿主机 `127.0.0.1`。修改端口可在 `.env` 设置 `APP_HOST_PORT=18080`，再执行 `docker compose up -d`，访问 `http://127.0.0.1:18080`。

### 8.4 状态与日志

```powershell
docker compose ps
docker compose logs -f app
docker compose logs -f mysql
docker compose logs -f milvus
docker compose stats
```

健康检查：

```powershell
docker compose exec app python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8080/').status)"
```

应返回 `200`。也可访问 `/api/agents` 检查三个 Agent 是否在线。

### 8.5 停启与更新

```powershell
docker compose stop                                      # 暂停并保留容器和数据
docker compose up -d                                     # 重新启动
docker compose down                                      # 移除容器和网络，保留命名卷数据
docker compose up -d --build --force-recreate app        # 修改源码后重建应用
docker images smartvoyage                                # 查看应用镜像
```

### 8.6 数据卷与重置

| 数据卷 | 内容 |
|---|---|
| `smartvoyage_mysql_data` | MySQL 文件 |
| `smartvoyage_milvus_data` | Milvus 运行数据 |
| `smartvoyage_etcd_data` | Milvus 元数据 |
| `smartvoyage_minio_data` | Milvus 对象存储 |

MySQL 初始化脚本只在空的 `mysql_data` 首次启动时执行。已有数据后修改 SQL 再重启不会自动重跑；生产环境应使用版本化迁移工具。

以下命令会删除全部容器、网络和数据卷：

```powershell
docker compose down -v
docker compose up -d --build
```

只有在明确接受 MySQL、Milvus、etcd、MinIO 数据全部丢失时，才使用第一条命令重建演示环境。

### 8.7 局域网与公网

默认 `APP_BIND_ADDRESS=127.0.0.1`，其他设备不能访问。可信局域网演示可设置 `APP_BIND_ADDRESS=0.0.0.0`，重建 `app` 后让同网设备访问 `http://本机局域网IP:8080`，并允许 Windows 防火墙的专用网络访问。

项目当前没有完整登录鉴权，访客可能共享对话记忆，后端持有付费 API Key。不要把家用电脑端口直接映射公网；公网需要 HTTPS 反向代理、认证、用户级会话隔离、限流和密钥预算。临时演示可使用受控隧道。

## 常见问题

### 本地启动提示端口 8080 已被监听

通常是 Docker 的 `app` 容器仍在运行。执行 `docker compose ps` 查看。本机脚本和 Docker `app` 二选一：继续用 Docker 直接访问网站；改回本机先 `docker compose down`，再 `python start_all.py`。其他业务端口冲突也先关闭旧进程。

### 提示缺少 Python 包

确认启动器和依赖在同一环境：

```powershell
python -c "import sys; print(sys.executable)"
python -m pip install -r requirements.txt
```

也可用 `start_all.py --python` 指定解释器。

### 数据库连接失败

检查 `.env` 的 MySQL 五项配置。本机通常是 `127.0.0.1`；Docker 中 Compose 覆盖为 `mysql`。确认服务已启动、账号可登录、表结构已导入。

### 旅游团无结果或 Milvus 报错

确认 Milvus 和 Embedding 配置有效，并执行 `python scripts\init_milvus.py`。该步骤会重建集合并产生 Embedding 请求。

### 页面能打开但回答失败

查看 `logs/app.log` 或 `docker compose logs -f app`，检查模型 Key、Embedding Key、天气 Key、网络超时和下游 MCP/A2A 状态。

### Docker 镜像或包下载超时

检查 Docker 网络与代理，在本地 `.env` 覆盖镜像和 `PIP_INDEX_URL`。镜像与包源必须实际可访问。

### 修改 SQL 后 Docker 数据未变化

初始化只在空 MySQL 卷首次启动执行。使用迁移工具更新已有库，或明确接受数据清空后执行 `docker compose down -v` 再重建。

## 示例问题

以下问题与 `database/seed.sql` 配套：

```text
查一下2027年1月20日北京到成都最早的火车，二等座还有多少张？
2027年1月20日北京飞成都，经济舱最便宜的是哪一班？
2027年1月20日成都邓紫棋演唱会有哪些票档？
2027年1月20日成都取车、成都还车，经济型自动挡最便宜多少钱一天？
境外型旅行保险里保额最高的是哪款？
```

测试前可点击“清空记忆”或调用 `POST /api/memory/clear`，避免旧对话干扰。

## 已知限制

- `order_*` 均为模拟预订，不创建真实订单、不扣库存、不支付。
- `car_rentals` 只有取车日期、日租金和库存，没有还车日期与多日计费。
- `tour_groups` 需要手动初始化，空集合应明确拒答。
- 短期记忆只保留最近 10 条消息，跨任务实体继承仍可改进。
- 进程内记忆是全局对象，不适合直接作为多租户公网服务。
- 多参数 MCP 工具经 `python-a2a` 转换时参数 Schema 约束较弱，模型可能生成多余参数。
- PyMilvus ORM 风格 API 会产生弃用警告，升级依赖后需要回归测试。

