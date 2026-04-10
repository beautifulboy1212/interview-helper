# AI 面试模拟系统

基于 FastAPI + LangGraph 的智能面试模拟平台，通过多 Agent 流水线对候选人进行深度技术评估，并将评估结果向量化存储，支持人才检索。

## 系统流程

```
┌─────────────────────────────────────────────────────────────────────┐
│                          完整面试流程                                 │
└─────────────────────────────────────────────────────────────────────┘

1. 简历输入
   POST /api/v1/interview/submit
   候选人提交结构化简历（姓名、技能栈、工作年限等 15 个字段）
        │
        ▼
2. 生成模拟测试环境
   大模型（Ingestion Agent + Battlefield Agent）解析简历 DNA，
   针对候选人技术栈生成私有战场：
   - 定制化代码片段（含隐藏 Bug）
   - 事故场景还原
   - 伏击问题列表
   结果通过 WebSocket 实时推送至前端，渲染为交互式代码编辑器
        │
        ▼
3. 实时代码面试（WebSocket）
   前端建立 WebSocket 连接，X-RAG Agent 实时监控候选人代码输入：
   - 检测代码变更，动态提出追问（最多 3 轮）
   - 每轮分析：漏洞图谱 / 异常检测 / 下一轮攻击向量
   候选人通过 POST /api/v1/interview/respond 提交每轮回答
        │
        ▼
4. 综合能力评估
   候选人点击提交后，Oracle Judge Agent 汇总所有轮次数据：
   - 代码质量 + 问题回答综合打分
   - 输出 20 维能力评估（语言熟练度 / 系统设计 / 算法思维 等）
   POST /api/v1/interview/evaluate
        │
        ▼
5. 结果返回 & 持久化
   评估结果以 JSONschema 格式返回前端，同时异步写入两个数据库：
   ┌─────────────────────────────────────────────────────┐
   │  MySQL（ability_taxonomy_nodes）                     │
   │  按维度存储每位候选人的能力节点和评分证据             │
   ├─────────────────────────────────────────────────────┤
   │  PostgreSQL + pgvector（candidate_vectors）          │
   │  将 20 维分数归一化为向量，支持后续相似度检索         │
   └─────────────────────────────────────────────────────┘
        │
        ▼
6. 人才检索
   POST /api/v1/talent/search
   客户端传入 20 维能力期望向量（0-100 分数），
   系统在 pgvector 中执行余弦相似度匹配，
   返回最符合要求的前 3 位候选人及其相似度得分
```

## 接口速览

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/v1/interview/submit` | 提交简历，获取个性化题库 |
| POST | `/api/v1/interview/evaluate` | 提交答题结果，获取 20 维能力评估 |
| POST | `/api/v1/interview/respond` | 提交单轮回答（多轮 X-RAG 场景） |
| POST | `/api/v1/talent/search` | 人才检索：余弦相似度匹配前三位候选人 |
| GET  | `/api/v1/ask` | 直接 LLM 单轮对话 |
| GET  | `/api/v1/health` | 服务健康检查 |

## 快速开始

```bash
# 1. 复制环境变量
cp .env.example .env
# 编辑 .env，填入 TONGYI_API_KEY、数据库连接等

# 2. 启动服务
uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# 3. 查看交互式文档
# http://127.0.0.1:8000/docs
```

## 环境依赖

- Python 3.14+
- MySQL 8.0+（存储能力分类节点）
- PostgreSQL 15+ with pgvector 扩展（存储候选人能力向量）
- Redis（存储多轮面试会话状态）
- 阿里云通义大模型 API Key（DashScope）
