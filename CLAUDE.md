# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 常用命令

本项目使用 `uv` 管理依赖，环境中没有 `pip`。

```bash
# 启动开发服务器
uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# 添加依赖
uv add <package>

# 执行一次性 Python 脚本 / 验证
uv run python -c "..."
```

项目目前没有测试文件。

## 架构总览

**FastAPI + LangGraph 面试模拟系统，数据层使用 MySQL 和 Redis。**

真正的应用入口是 `app/main.py`（根目录的 `main.py` 只是占位文件）。它在 `/api/v1` 下注册路由器，并通过 lifespan 调用 `init_db()` / `close_db()`。

### 核心业务：AI 面试流水线

系统有两条并行路径：

**旧路径（`/interview`、`/interview/respond`、`/agent`）**：提交简历原文，走完整 LangGraph 图流水线。

**新路径（`/interview/submit` → `/interview/evaluate`）**：
- A 路由：提交结构化简历（15 字段），直接调用 `question_bank_agent` 生成 20 道选择题，`bank_id` 缓存在内存 `_bank_cache`（生产环境应换 Redis）
- B 路由：提交 `bank_id` + 答题列表，调用 `evaluation_agent` 生成 20 维能力评估，自动写入 MySQL（`ability_taxonomy_nodes`）和 PostgreSQL pgvector（`candidate_vectors`）

**人才检索路径（`/talent/search`）**：
- 传入 20 维能力期望向量（0-100 分数），在 pgvector 中用余弦相似度检索最匹配的前 top_k 位候选人
- 服务层：`app/service/talent_service.py`
- CRUD 层：`app/crud/candidate_vector.py` 的 `search_similar` 函数
- 向量数据存储在独立的 PostgreSQL 数据库（`settings.pgvector_url`），启动时自动建表并启用 pgvector 扩展

### LangGraph 图结构（`app/config/config_ai.py`）

手写的 `StateGraph`，状态类型为 `InterviewState`，线性流水线如下：

```
START → ingestion → log_ingestion → battlefield → log_battlefield
      → xrag → log_xrag ──┐
                           ├─ [current_xrag_round < MAX_XRAG_ROUNDS=3] → xrag（循环）
                           └─ [达到上限] → oracle_judge → log_oracle_judge → END
```

- `ingestion_node`：调用 `ingestion_agent` 提取简历 DNA，结果存入 `candidate_dna`；若已有则跳过（session 复用）
- `battlefield_node`：调用 `battlefield_agent` 渲染私有战场，结果存入 `battlefield_json`；若已有则跳过
- `xrag_node`：调用 `xrag_agent` 进行代码 Diff 审讯，累积到 `xrag_rounds` 列表
- `oracle_judge_node`：汇总所有轮次，调用 `oracle_judge_agent` 生成最终评分，写入 `final_verdict`

`get_agent()` 是 `async` 函数，因为需要 `await asetup()` 初始化 `AsyncRedisSaver`。checkpointer 通过显式传入 `AsyncRedis` 客户端来构建，以绕过 `redisvl` 内部从环境变量查找连接信息的问题：

```python
redis_client = AsyncRedis.from_url(settings.redis_url)
_checkpointer = AsyncRedisSaver(redis_client=redis_client, ttl={...})
await _checkpointer.asetup()
```

传入 `session_id` 时，checkpointer 会从 Redis 恢复该会话的历史状态，实现多轮记忆；不传则每次调用完全无状态。

### SubAgents（`app/config/config_subagent.py`）

六个 `@tool` 函数，每个内部用 `create_react_agent` 包装独立 LLM 调用：

| Agent | 用途 | temperature |
|---|---|---|
| `ingestion_agent` | 简历 DNA 提取 | 0.0 |
| `battlefield_agent` | 私有战场渲染 | 0.9 |
| `xrag_agent` | 代码 Diff 审讯 | 0.2 |
| `oracle_judge_agent` | 最终评分确权 | 0.0 |
| `question_bank_agent` | 20 题题库生成 | 0.7 |
| `evaluation_agent` | 20 维能力评估 | 0.0 |

所有 subagent 均挂载了 `read_file` + `write_file` 工具。新增 subagent：在 `config_subagent.py` 定义后追加到 `SUBAGENTS` 列表。

### Skills（`app/config/config_skills.py`）

原子工具：`calculator`、`get_current_time`、`text_length`、`format_json`。`read_file` / `write_file` 已定义但**未加入 `SKILLS` 列表**（仅供 subagent 使用）。新增 skill：定义 `@tool` 后追加到 `SKILLS` 列表。

### 系统提示词（`app/config/interview_prompts.py`）

所有 Agent 的 system prompt 集中在此文件，包括 `INGESTION_SYSTEM_PROMPT`、`BATTLEFIELD_SYSTEM_PROMPT`、`XRAG_SYSTEM_PROMPT`、`ORACLE_JUDGE_SYSTEM_PROMPT`、`QUESTION_BANK_SYSTEM_PROMPT`、`EVALUATION_SYSTEM_PROMPT`。

### 配置（`app/core/config.py`）

`pydantic_settings.BaseSettings` 从项目根目录的 `.env` 文件读取配置。字段分组：

- **应用**：`app_name`、`app_env`、`debug`、`host`、`port`
- **数据库**：`database_url`（MySQL，通过 `aiomysql`）
- **通义大模型**：`tongyi_api_key`、`tongyi_base_url`、`tongyi_model`、`tongyi_temperature`、`tongyi_max_tokens`
- **Redis 记忆**：`redis_url`、`redis_history_key_prefix`、`redis_history_ttl_seconds`

`.env.example` 是所有必填变量的规范参考。

### 数据库（`app/core/database.py`）

SQLAlchemy 异步引擎，驱动为 `aiomysql`。`Base`（DeclarativeBase）定义于此，所有 ORM 模型均继承它。`init_db()` 在启动时调用 `Base.metadata.create_all`（仅限开发环境，生产环境应使用 Alembic 迁移）。
