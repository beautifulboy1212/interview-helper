"""
routes.py —— API 路由

端点：
    GET  /health                    服务健康检查
    GET  /hello                     Hello World
    GET  /ask                       直接 LLM 单轮对话
    POST /interview                 提交简历，启动完整面试流水线（旧）
    POST /interview/respond         候选人提交回答（多轮 X-RAG 场景）
    POST /interview/submit          A 路由：提交结构化简历，返回个性化题库
    POST /interview/evaluate        B 路由：提交答题结果，返回 20 维能力评估
    POST /talent/search             人才检索：余弦相似度匹配前三位候选人
    GET  /agent                     兼容旧接口
"""

import json
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import check_db_health, get_db
from app.core.pgvector_db import get_pgvector_db
from app.crud.ability_taxonomy import upsert_from_evaluation
from app.crud.candidate_vector import upsert_candidate_vector
from app.service.talent_service import search_talents_by_vector
from app.service.ai_service import (
    chat,
    run_interview,
    run_agent,
    submit_response,
    generate_code_questions,
    evaluate_code_submission,
    generate_question_bank,
    evaluate_answers,
)

router = APIRouter()


# ---------------------------------------------------------------------------
# Pydantic 模型
# ---------------------------------------------------------------------------

class ResumeSubmitRequest(BaseModel):
    """A 路由请求体 —— 候选人简历（15 个字段）"""
    name:               str  = Field(..., description="姓名")
    email:              str  = Field(..., description="邮箱")
    phone:              str  = Field(..., description="手机号")
    school:             str  = Field(..., description="毕业院校")
    major:              str  = Field(..., description="专业")
    degree:             str  = Field(..., description="学历，如 本科/硕士/博士")
    graduation_year:    int  = Field(..., description="毕业年份，如 2022")
    years_of_exp:       int  = Field(..., description="工作年限（整数）")
    current_title:      str  = Field(..., description="当前职位，如 后端工程师")
    target_position:    str  = Field(..., description="应聘岗位")
    skills:             List[str] = Field(..., description="技能列表，如 ['Python','FastAPI','MySQL']")
    project_highlights: str  = Field(..., description="核心项目经历（200 字以内）")
    github_url:         Optional[str] = Field(None, description="GitHub 主页（可选）")
    self_evaluation:    str  = Field(..., description="自我评价（100 字以内）")
    expected_salary:    str  = Field(..., description="期望薪资，如 20k-25k")


class QuestionOption(BaseModel):
    A: str
    B: str
    C: str
    D: str


class Question(BaseModel):
    id:              int
    category:        str
    difficulty:      str
    target_skill:    str
    question:        str
    options:         QuestionOption


class QuestionBankResponse(BaseModel):
    """A 路由响应体 —— 题库（隐藏正确答案，仅返回题目）"""
    bank_id:          str
    candidate_name:   str
    generated_at:     str
    total_questions:  int
    questions:        List[Question]
    # 内部保存完整题库（含答案），用于 B 路由评估
    _raw_bank:        str = ""


class AnswerItem(BaseModel):
    question_id: int  = Field(..., description="题目 ID，对应题库中的 id 字段")
    selected:    str  = Field(..., description="选择的选项，A/B/C/D")


class EvaluateRequest(BaseModel):
    """B 路由请求体"""
    bank_id:    str             = Field(..., description="题库 ID，来自 A 路由响应的 bank_id")
    answers:    List[AnswerItem] = Field(..., description="答题列表")


class DimensionScore(BaseModel):
    score:    float
    evidence: str
    gap:      str


class AccuracyStats(BaseModel):
    correct: int
    total:   int
    rate:    float


class FraudSignal(BaseModel):
    signal:   str
    severity: str


class EvaluationResponse(BaseModel):
    """B 路由响应体 —— 20 维能力评估"""
    eval_id:                  str
    candidate_name:           str
    evaluated_at:             str
    overall_score:            float
    hire_recommendation:      str
    dimensions:               Dict[str, DimensionScore]
    accuracy_by_difficulty:   Dict[str, AccuracyStats]
    accuracy_by_category:     Dict[str, AccuracyStats]
    strongest_areas:          List[str]
    critical_gaps:            List[str]
    fraud_signals:            List[FraudSignal]
    onboarding_recommendation: str
    interview_next_steps:     str


# 内存缓存：bank_id → {profile, raw_bank}（生产环境应换 Redis）
_bank_cache: Dict[str, Dict[str, Any]] = {}


# ---------------------------------------------------------------------------
# 基础端点
# ---------------------------------------------------------------------------

@router.get("/health")
async def health_check(db: AsyncSession = Depends(get_db)):
    health = await check_db_health()
    tables_result = await db.execute(text("SHOW TABLES"))
    table_names = [row[0] for row in tables_result.fetchall()]
    all_data: dict[str, list] = {}
    for table in table_names:
        rows_result = await db.execute(text(f"SELECT * FROM `{table}`"))
        columns = list(rows_result.keys())
        rows = [dict(zip(columns, row)) for row in rows_result.fetchall()]
        all_data[table] = rows
    overall = "ok" if health["status"] == "ok" else "degraded"
    return {"status": overall, "database": health, "tables": table_names, "data": all_data}


@router.get("/hello")
def hello():
    return {"message": "Hello, World!"}


@router.get("/ask")
async def ask(question: str):
    answer = await chat(question)
    return {"answer": answer}


# ---------------------------------------------------------------------------
# A 路由：提交简历 → 生成 Python 代码题（1-3 题）
# ---------------------------------------------------------------------------

@router.post(
    "/interview/submit",
    summary="提交简历，获取个性化 Python 代码题",
    response_description="1-3 道 Python 编程题（含 starter_code，不含隐藏测试用例）",
)
async def submit_resume(req: ResumeSubmitRequest):
    """
    候选人提交结构化简历，系统调用 CodeQuestion Agent 生成 1-3 道 Python 代码题。

    - 题目根据候选人技能栈、学历、工作年限动态生成
    - 难度分布：< 2 年经验 1 题 / 2-5 年 2 题 / > 5 年 3 题
    - 响应中包含 starter_code，候选人在前端 Python 编辑器中编写
    - 返回的 `bank_id` 需在 WebSocket 连接和 B 路由中使用
    """
    profile = req.model_dump()
    raw_bank_str = await generate_code_questions(profile)

    # 解析 agent 返回的 JSON
    match = __import__("re").search(r"\{.*\}", raw_bank_str, __import__("re").DOTALL)
    try:
        bank_data = json.loads(match.group() if match else raw_bank_str)
    except Exception:
        return {"raw": raw_bank_str, "bank_id": None}

    bank_id = bank_data.get("bank_id", "unknown")

    # 缓存完整题库（含隐藏测试用例）供 WebSocket 和 B 路由使用
    _bank_cache[bank_id] = {
        "profile":  profile,
        "raw_bank": raw_bank_str,
    }

    # 剥离隐藏测试用例后返回给前端
    problems_for_frontend = []
    for p in bank_data.get("problems", []):
        problems_for_frontend.append({
            "id":                p.get("id"),
            "title":             p.get("title"),
            "difficulty":        p.get("difficulty"),
            "target_skill":      p.get("target_skill"),
            "description":       p.get("description"),
            "function_signature": p.get("function_signature"),
            "examples":          p.get("examples", []),
            "constraints":       p.get("constraints", []),
            "starter_code":      p.get("starter_code"),
            "evaluation_focus":  p.get("evaluation_focus"),
        })

    return {
        "bank_id":        bank_id,
        "candidate_name": bank_data.get("candidate_name"),
        "generated_at":   bank_data.get("generated_at"),
        "total_problems": bank_data.get("total_problems"),
        "problems":       problems_for_frontend,
        "ws_url":         f"/ws/code/{bank_id}",  # WebSocket 连接地址
    }


# ---------------------------------------------------------------------------
# B 路由：提交代码 + Q&A → 20 维能力评估
# ---------------------------------------------------------------------------

class CodeSubmission(BaseModel):
    problem_id:         int
    final_code:         str
    time_taken_seconds: int


class CodeEvaluateRequest(BaseModel):
    """B 路由请求体（代码题版本）"""
    bank_id:     str = Field(..., description="题库 ID，来自 A 路由响应的 bank_id")
    submissions: List[CodeSubmission] = Field(..., description="代码提交列表")


@router.post(
    "/interview/evaluate",
    summary="提交代码 + Q&A，获取 20 维能力评估",
    response_description="20 维能力评价 JSON，含总分、录用建议、代码分析、Q&A 分析",
)
async def evaluate_candidate(
    req: CodeEvaluateRequest,
    db: AsyncSession = Depends(get_db),
    pg: AsyncSession = Depends(get_pgvector_db),
):
    """
    候选人完成代码编写并提交，系统调用 Evaluation Agent 生成 20 维能力评估报告。

    评估维度（共 20 维）：
    language_proficiency / framework_depth / algorithm_thinking / system_design_sense /
    database_mastery / security_awareness / concurrency_understanding / debugging_instinct /
    architecture_vision / devops_literacy / performance_sensitivity / error_handling_discipline /
    api_design_intuition / testing_maturity / cloud_native_fluency / data_modeling_skill /
    cross_domain_synthesis / trap_resistance / knowledge_consistency / seniority_alignment

    - `bank_id` 必须与 A 路由返回的 `bank_id` 一致
    - `submissions` 为代码提交列表（problem_id / final_code / time_taken_seconds）
    - WebSocket Q&A 记录自动从 _bank_cache 中读取
    - 评估完成后自动将能力节点写入 MySQL（ability_taxonomy_nodes）
      并将 20 维向量写入 PostgreSQL pgvector（candidate_vectors）
    """
    cached = _bank_cache.get(req.bank_id)
    if not cached:
        return {
            "error": f"bank_id '{req.bank_id}' 不存在或已过期，请重新提交简历获取题库",
            "code": 404,
        }

    # 解析题目列表
    problems_raw = cached.get("raw_bank", "")
    problems = []
    try:
        m = __import__("re").search(r"\{.*\}", problems_raw, __import__("re").DOTALL)
        bank_data = json.loads(m.group() if m else problems_raw)
        problems = bank_data.get("problems", [])
    except Exception:
        pass

    # 提取 WebSocket Q&A 记录
    qa_transcript = cached.get("qa_transcript", [])

    # 构建 submissions 列表
    submissions_list = [
        {
            "problem_id":          s.problem_id,
            "final_code":          s.final_code,
            "passed_hidden_tests": None,  # 可选：后端运行隐藏测试用例
            "time_taken_seconds":  s.time_taken_seconds,
        }
        for s in req.submissions
    ]

    raw_eval = await evaluate_code_submission(
        candidate_profile=cached["profile"],
        problems=problems,
        submissions=submissions_list,
        qa_transcript=qa_transcript,
    )

    match = __import__("re").search(r"\{.*\}", raw_eval, __import__("re").DOTALL)
    try:
        eval_data = json.loads(match.group() if match else raw_eval)
    except Exception:
        return {"raw": raw_eval}

    candidate_name = cached["profile"].get("name", "unknown")
    dimensions     = eval_data.get("dimensions", {})
    overall_score  = eval_data.get("overall_score", 0)
    hire_rec       = eval_data.get("hire_recommendation", "")

    # 1. 写入 MySQL ability_taxonomy_nodes
    await upsert_from_evaluation(
        db,
        candidate_name=candidate_name,
        eval_dimensions=dimensions,
        overall_score=overall_score,
        hire_recommendation=hire_rec,
    )

    # 2. 写入 pgvector candidate_vectors
    await upsert_candidate_vector(
        pg,
        candidate_name=candidate_name,
        bank_id=req.bank_id,
        eval_data=eval_data,
    )

    return eval_data


# ---------------------------------------------------------------------------
# 旧接口兼容
# ---------------------------------------------------------------------------

class InterviewRequest(BaseModel):
    resume_text: str
    session_id:  Optional[str] = None


class RespondRequest(BaseModel):
    candidate_response: str
    session_id:         str


@router.post("/interview")
async def start_interview(req: InterviewRequest):
    """旧接口：提交简历原文，启动完整 Ingestion→Battlefield→X-RAG→Oracle 流水线。"""
    verdict = await run_interview(req.resume_text, session_id=req.session_id)
    return {"verdict": verdict, "session_id": req.session_id}


@router.post("/interview/respond")
async def respond_to_interview(req: RespondRequest):
    """旧接口：候选人提交回答，触发下一轮 X-RAG 追问。"""
    result = await submit_response(req.candidate_response, session_id=req.session_id)
    return {"result": result, "session_id": req.session_id}


@router.get("/agent")
async def agent(
    question: str,
    session_id: Optional[str] = Query(default=None),
):
    answer = await run_agent(question, session_id=session_id)
    return {"answer": answer, "session_id": session_id}


# ---------------------------------------------------------------------------
# 人才检索
# ---------------------------------------------------------------------------

class TalentSearchRequest(BaseModel):
    """人才检索请求：传入 20 维能力期望向量（0-100 分数），返回最匹配的前 top_k 位候选人。"""
    query_vector: List[float] = Field(
        ...,
        min_length=20,
        max_length=20,
        description="20 维能力期望向量（0-100 分数），顺序固定：language_proficiency / "
                    "framework_depth / algorithm_thinking / system_design_sense / "
                    "database_mastery / security_awareness / concurrency_understanding / "
                    "debugging_instinct / architecture_vision / devops_literacy / "
                    "performance_sensitivity / error_handling_discipline / "
                    "api_design_intuition / testing_maturity / cloud_native_fluency / "
                    "data_modeling_skill / cross_domain_synthesis / trap_resistance / "
                    "knowledge_consistency / seniority_alignment",
    )
    top_k: int = Field(default=3, ge=1, le=10, description="返回候选人数量，默认 3")
    min_score: float = Field(default=0.0, ge=0.0, le=1.0, description="最低相似度阈值（0-1），默认 0")


@router.post(
    "/talent/search",
    summary="人才检索：余弦相似度匹配",
    response_description="返回最匹配的前 top_k 位候选人，按相似度降序排列",
)
async def search_talents(
    req: TalentSearchRequest,
    pg: AsyncSession = Depends(get_pgvector_db),
):
    """
    根据 20 维能力期望向量，在 pgvector 中检索最匹配的候选人。

    - `query_vector`：20 维能力期望分数（0-100），顺序与评估维度一致
    - `top_k`：返回候选人数量，默认 3
    - `min_score`：最低相似度阈值（0-1），低于此值的候选人不返回

    返回字段：
    - `candidate_name`：候选人姓名
    - `bank_id`：题库 ID
    - `overall_score`：总分
    - `hire_recommendation`：录用建议
    - `cosine_similarity`：余弦相似度（0-1，越接近 1 越匹配）
    - `created_at`：评估时间
    """
    return await search_talents_by_vector(
        pg,
        query_vector=req.query_vector,
        top_k=req.top_k,
        min_score=req.min_score,
    )
