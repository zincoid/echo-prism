# 贡献指南 (Contributing to EchoPrism)

感谢关注与参与 EchoPrism 的开发。为保持代码库结构清晰、低耦合且易于维护，请在提交代码前阅读以下架构契约与开发规范。

---

## 一、本地开发环境准备

- **Python**: `>= 3.12`（推荐使用 [`uv`](https://docs.astral.sh/uv/) 管理虚拟环境与依赖锁）
- **Node.js**: `>= 22`
- **基础容器**（运行全栈联调时按需启动）: Docker Compose (`PostgreSQL 16 pgvector`、`Redis 7`、`RabbitMQ 3.13`)

```bash
# 后端依赖安装与测试
cd backend
uv sync --dev
uv run ruff check app tests
uv run pytest -q

# 前端依赖安装与类型构建检查
cd ../frontend
npm install
npm run build
```

---

## 二、分层边界与代码可读性红线

`backend/tests/test_architecture.py` 会在每次测试与 CI 中通过 Python `ast` 静态扫描强制校验以下规则：

1. **单向依赖契约**：
   - `app/domain/` 仅允许依赖 Python 标准库与 `pydantic`，零外部 I/O SDK。
   - `app/datasources/`、`app/pipeline/`、`app/agent/` 严禁导入 `app.infra`、`app.services`、`app.api` 以及 `sqlalchemy / asyncpg / redis / aio_pika / fastapi` 等基础设施包。
   - `app/infra/{db,redis,mq,llm}` 四个驱动子包物理隔离，**严禁互相导入**。
   - `app/services/` 负责用例编排，严禁内联 SQL 语句、Prompt 模板或平台分支判断（`if source_type == "..."`）。
2. **模块体量与清晰度**：
   - 单个 `.py` 文件保持职责单一（不超过架构守卫设定的单文件行数上限），优先使用早返回（Early Return）保持函数缩进 `<= 3` 层。
   - 跨模块边界统一使用 Pydantic v2 模型或 Python `Protocol`，避免传递裸 `dict[str, Any]`。

---

## 三、如何扩展一个新的数据源适配器 (`DataSourceAdapter`)

得益于平台无关的 `CanonicalDataset` 与 `MetricDefinition` 自描述扩展指标机制，接入新平台（例如微博动态 `weibo`、知乎回答等）**无需修改任何数据库表结构、`services/` 或 `agent/` 代码**：

1. **实现 `DataSourceAdapter` 协议**：在 `backend/app/datasources/` 下新建适配器模块（如 `weibo.py`），实现 `domain/ports.py` 中的三个方法：
   - `compute_fingerprint(spec: SourceSpec) -> str`：计算幂等去重摘要；
   - `validate(spec: SourceSpec) -> None`：执行快速边缘校验（若涉及外部 URL，务必调用 `datasources/url_safety.py` 的 `validate_safe_url` 拦截私网与重定向 SSRF）；
   - `fetch(spec: SourceSpec) -> CanonicalDataset`：将平台原始数据映射为 `ContentItem` 与 `FeedbackItem`，并将该平台特有的数值指标（如转发层级、超话热度等）声明在 `metric_definitions: list[MetricDefinition]` 与 `ContentItem.ext_metrics` 中——SQL 沙箱会自动将其投影为 `v_items` 的强类型列。
2. **在入口容器中注册**：在 `backend/app/api/deps.py` 的 `AppContainer.__init__` 中调用 `self.registry.register(WeiboAdapter(...))`。
3. **补充纯内存单测**：使用 `httpx.MockTransport` 或本地字节样本在 `backend/tests/` 下添加对应单测，确保无需外网即可复现验证。

---

## 四、提交 Pull Request 前检查清单

请在提交前确认以下全部命令零告警通过：

```bash
cd backend
uv run ruff format --check app tests
uv run ruff check app tests
uv run pytest -q
uv run python ../eval/runner.py --mode dry-run

cd ../frontend
npm run build
```
