# EchoPrism

**多源内容数据与互动评论归因 Agent 平台** — 面向视频作品、社媒动态、图文帖子及业务导出数据包的可溯源互动数据与评论归因分析系统。

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB.svg)](./backend/pyproject.toml)
[![LangGraph](https://img.shields.io/badge/Agent-LangGraph-10B981.svg)](./backend/app/agent/graph.py)
[![Vue 3](https://img.shields.io/badge/Frontend-Vue%203%20%2B%20TS%20%2B%20Tailwind%20v4-42b883.svg)](./frontend/package.json)

EchoPrism 基于 **`LangGraph` 有状态循环状态图**协同 **PostgreSQL 只读统计 SQL 沙箱**、**`pgvector` HNSW + `pg_trgm` 混合检索 (`RRF`)** 与 **`scikit-learn` 批处理语义聚类**，配合确定性证据编号强回填与数值一致性硬核验，使每一条分析结论与每一张图表均可一键回溯至底层统计明细与用户原话。

---

## 核心特性

- **多源异构接入与平台无关领域模型**：基于 `DataSourceAdapter` 多态端口与 `DataSourceRegistry` 注册表，内置 **B 站公开内容及楼中楼适配器**（含 WBI 签名与短链二次防 SSRF 校验）和 **多编码 CSV/ZIP 数据包适配器**（`charset-normalizer` + `Polars` 自动编码识别、中英文别名列映射与扩展数值指标 `MetricDefinition` 自动推断），零闲置平台专属冗余字段。
- **四步批处理富化流水线**：数据入库前自动完成 **刷屏/控评哈希折叠**（保留回复树完整性并记录 `duplicate_weight`）→ **并发微批小模型情感/意图/焦点打标** → **1024 维批量向量化（支持故障优雅降级）** → **`scikit-learn` 归一化 K-Means + 轮廓系数自动选簇**。
- **`LangGraph` 循环调查与三层防幻觉闭环**：
  1. **调查闭环**：`planner -> investigator <-> tools -> synthesizer -> verifier -> critic`，未通过质检自动打回补充查库（受工具步数与轮次双重预算保护，支持节点级 `checkpoint_json` 断点续跑）。
  2. **只读 SQL 沙箱**：`sqlglot` AST 编译器强制校验单条 `SELECT`，自动注入绑定当前 `dataset_id` 并投影扩展指标列的动态 CTE 视图，配合 PostgreSQL `READ ONLY` 事务与 `3000ms` 超时熔断。
  3. **确定性回填与确定性图表**：大模型仅输出结论文本、证据编号（`[S*]` / `[M*]` / `[C*]` / `[R*]`）与轻量图表意图（`ChartIntent`）；Python `verifier` 节点强行剔除伪造编号、正则比对正文与表格数字，并由真实证据行确定性生成 `ECharts 5` 配置。
- **双队列异步削峰与跨队列死信重投**：基于 RabbitMQ Direct 主交换机 + Fanout 15s TTL/DLX 延迟重试 + 死信台账（支持管理端一键重置状态并重投），配合 `limits.aio` 双层滑动窗口限流与“先订阅 Redis Pub/Sub、再读 PG 快照”的零丢包 SSE 实时流。
- **三栏可溯源交互工作台**：`Vue 3 + TypeScript + Pinia + Tailwind CSS v4 + ECharts 5` 构建，支持点击任意引用角标或图表联动右侧证据抽屉高亮原话/SQL 表、基于只读沙箱的多轮有据追问，以及免后端的 **`?demo` 离线交互预览模式**。

---

## 系统架构

### 1. 四层单向依赖架构

后端遵循自外向内的严格单向依赖，`domain`、`datasources`、`pipeline`、`agent` 四个核心业务层零数据库/Redis/MQ/Web 框架依赖（由 `tests/test_architecture.py` 基于 `ast` 自动扫描守护）：

```mermaid
flowchart TD
    subgraph Entry["1. 协议接入层"]
        API["api/ (FastAPI HTTP & EventSourceResponse SSE)"]
        Worker["worker.py (RabbitMQ 异步消费入口)"]
    end

    subgraph App["2. 应用编排层"]
        Services["services/ (Auth / Dataset / Analysis / Admin)"]
    end

    subgraph Core["3. 纯业务与 AI 核心层 (零基础设施 SDK 导入)"]
        Datasources["datasources/ (Bilibili / Polars CSV 适配器)"]
        Pipeline["pipeline/ (折叠 -> 批打标 -> 向量化 -> K-Means)"]
        Agent["agent/ (LangGraph StateGraph / Verifier / ECharts / Followup)"]
        Domain["domain/ (Pydantic v2 契约 + 3 个 Protocol 端口)"]
    end

    subgraph Infra["4. 基础设施驱动层 (四子包物理隔离互不导入)"]
        DB["infra/db/ (SQLAlchemy 2.0 / sqlglot 沙箱 / HNSW+pg_trgm RRF)"]
        Redis["infra/redis/ (Session / 内置 Lock / limits.aio 限流 / PubSub)"]
        MQ["infra/mq/ (aio-pika 拓扑 / Publisher Confirm / TTL 重试 & DLQ)"]
        LLM["infra/llm/ (langchain-openai 分级模型网关)"]
    end

    API --> Services
    Worker --> Services
    Services --> Datasources & Pipeline & Agent & Infra
    Datasources & Pipeline & Agent & Infra --> Domain
```

### 2. `LangGraph` 循环归因拓扑

```mermaid
flowchart LR
    Start((START)) -->|"新任务"| Planner["planner"]
    Start -.->|"resume_target 断点续跑"| Investigator & Synthesizer & Critic
    Planner --> Investigator["investigator"]
    Investigator -->|"含 tool_calls 且预算内"| Tools["tools (prebuilt ToolNode)"]
    Tools --> Investigator
    Investigator -->|"调查完成"| Synthesizer["synthesizer"]
    Synthesizer --> Verifier["verifier (纯确定性回填/数值校验/ECharts)"]
    Verifier --> Critic["critic"]
    Critic -->|"打回补查 (round < 2)"| Investigator
    Critic -->|"通过"| End((END))
```

---

## 目录结构

```text
echo-prism/
├── .github/workflows/ci.yml    # GitHub Actions (ruff + pytest + golden dry-run + vite build)
├── docker-compose.yml          # PostgreSQL 16 (pgvector) + Redis 7 + RabbitMQ 3.13
├── .env.example                # 环境变量与分级模型配置模板
├── examples/                   # 开箱即用的多内容与评论示例 CSV 数据集
├── backend/
│   ├── pyproject.toml          # Python 依赖、ruff 与 pytest 配置
│   ├── alembic.ini & migrations/
│   ├── app/
│   │   ├── domain/             # 纯领域模型、异常体系与 3 个核心 Protocol 端口
│   │   ├── datasources/        # 多源适配器注册表、B站采集与 Polars CSV/ZIP 解析
│   │   ├── pipeline/           # 刷屏折叠、微批打标、BGE 向量化与 scikit-learn 聚类
│   │   ├── agent/              # LangGraph 状态图、4 工具、硬核验器、ECharts 构建与追问
│   │   ├── services/           # 四大业务编排服务 (Auth / Dataset / Analysis / Admin)
│   │   ├── infra/              # db / redis / mq / llm 四大物理隔离驱动子包
│   │   ├── api/                # FastAPI 路由与 Cookie/Bearer 依赖注入装配
│   │   ├── main.py             # Web 服务入口
│   │   └── worker.py           # 异步队列消费 Worker 入口
│   └── tests/                  # 架构依赖守卫单测、沙箱安全单测、状态图与协议层单测
├── frontend/                   # Vue 3 + TypeScript + Pinia + Tailwind CSS v4 + ECharts 5
└── eval/                       # 离线黄金评测集 (golden_tasks.json) 与自动化评测器 (runner.py)
```

---

## 快速启动

### 方式一：仅预览前端三栏溯源工作台（免后端 / 免配置）

```bash
cd frontend
npm install
npm run dev
```

浏览器访问 `http://localhost:5173/?demo`（或在登录页点击 **开启离线演示工作台**），即可直接体验多内容归因报告、ECharts 图表联动、证据抽屉溯源、多轮追问与死信台账重投交互。

### 方式二：完整全栈启动

#### 1. 启动基础设施容器

```bash
cp .env.example .env
# 编辑 .env 填入 LLM_API_KEY（默认兼容 SiliconFlow / OpenAI 接口）
docker compose up -d
```

#### 2. 初始化后端与数据库迁移

```bash
cd backend
uv sync --dev
uv run alembic upgrade head
```

#### 3. 启动 API 服务与异步 Worker

```bash
# 终端 1：启动 FastAPI (端口 8000)
cd backend
uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# 终端 2：启动 RabbitMQ 异步消费 Worker
cd backend
uv run python -m app.worker
```

#### 4. 启动前端开发服务器

```bash
cd frontend
npm install
npm run dev
```

访问 `http://localhost:5173`，注册账号后即可上传 `examples/` 目录下的 CSV（或打包为 `items.csv + feedbacks.csv` 的 ZIP）或提交 B 站公开视频链接开始分析。

---

## 核心环境变量说明

| 变量名 | 默认值 | 说明 |
| :--- | :--- | :--- |
| `DATABASE_URL` | `postgresql+asyncpg://...` | PostgreSQL 16 (`pgvector` + `pg_trgm`) 连接串 |
| `REDIS_URL` | `redis://localhost:6379/0` | Redis 7（会话、内置分布式锁、`limits.aio` 限流与 Pub/Sub） |
| `RABBITMQ_URL` | `amqp://...` | RabbitMQ 3.13 AMQP 连接串 |
| `LLM_BASE_URL` | `https://api.siliconflow.cn/v1` | OpenAI 兼容模型网关地址 |
| `LLM_API_KEY` | 空 | 模型网关密钥 |
| `LLM_REASONING_MODEL` | `deepseek-ai/DeepSeek-V4.1-Flash` | 规划、工具调查、报告合成与追问主推理模型 |
| `LLM_FAST_MODEL` | `Qwen/Qwen3-30B-A3B-Instruct-2507` | 批量情感/意图打标、簇摘要与质检轻量模型 |
| `LLM_EMBEDDING_MODEL` | `Qwen/Qwen3-Embedding-0.6B` | 1024 维语义向量模型（可通过 `LLM_EMBEDDING_ENABLED=false` 关闭） |
| `RATE_LIMIT_USER_PER_MINUTE` | `10` | 单用户每分钟滑动窗口限流配额 |
| `AGENT_MAX_TOOL_STEPS` | `8` | 单次归因任务最大工具派发步数上限 |

---

## 测试与黄金评测集

```bash
# 运行后端静态检查、架构边界 AST 守卫与全套单元测试
cd backend
uv run ruff check app tests
uv run pytest -q

# 运行离线黄金评测集（dry-run 模式校验完整图闭环与评分卡；live 模式评测真实模型）
uv run python ../eval/runner.py --mode dry-run

# 运行前端 TypeScript 类型检查与生产构建
cd ../frontend
npm run build
```

---

## 扩展与贡献

新增社媒/内容数据源适配器（如微博动态、小红书笔记、应用商店评论）或新增分析模式的完整开发规范，请参阅 [CONTRIBUTING.md](./CONTRIBUTING.md)。

## 开源许可

本项目基于 [MIT License](./LICENSE) 开源。
