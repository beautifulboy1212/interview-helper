"""
config_ai.py —— 面试模拟系统 LangGraph 流水线

节点结构：
    START
      │
      ▼
    ingestion          提取简历 DNA（调用 ingestion_agent）
      │
      ▼
    battlefield        渲染私有战场（调用 battlefield_agent）
      │
      ▼
    xrag               代码 Diff 绞肉机（调用 xrag_agent，可多轮）
      │
      ├─[xrag_rounds < MAX_XRAG_ROUNDS] → xrag（循环追问）
      │
      └─[xrag_rounds >= MAX_XRAG_ROUNDS] → oracle_judge → END

State 字段：
    messages           主对话历史（add_messages reducer）
    resume_text        候选人简历原文
    candidate_dna      Ingestion Agent 输出的 DNA JSON 字符串
    battlefield_json   Battlefield Agent 输出的战场 JSON 字符串
    xrag_rounds        所有 X-RAG 轮次结果列表
    current_xrag_round 当前 X-RAG 轮次（0-indexed）
    candidate_response 候选人对当前问题的最新回答
    final_verdict      Oracle Judge 最终评分 JSON 字符串
    final_answer       对外暴露的最终回复（等同 final_verdict）

Redis 记忆：
    使用 AsyncRedisSaver 作为 checkpointer，按 session_id（thread_id）存储对话状态。
"""

import json

from typing import Annotated, List, Optional

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langchain_openai import ChatOpenAI
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.checkpoint.redis.aio import AsyncRedisSaver
from redis.asyncio import Redis as AsyncRedis
from typing_extensions import TypedDict

from app.config.config_subagent import (
    ingestion_agent,
    battlefield_agent,
    xrag_agent,
    oracle_judge_agent,
)
from app.config.config_log import (
    log_after_ingestion_node,
    log_after_battlefield_node,
    log_after_xrag_node,
    log_after_oracle_judge_node,
)
from app.core.config import settings

MAX_XRAG_ROUNDS = 3  # X-RAG 最大追问轮次


# ---------------------------------------------------------------------------
# 1. InterviewState
# ---------------------------------------------------------------------------

class InterviewState(TypedDict):
    messages:            Annotated[List[BaseMessage], add_messages]
    resume_text:         str                  # 候选人简历原文
    candidate_dna:       Optional[str]        # Ingestion 输出
    battlefield_json:    Optional[str]        # Battlefield 输出
    xrag_rounds:         List[str]            # 每轮 X-RAG 输出列表
    current_xrag_round:  int                  # 当前轮次
    candidate_response:  Optional[str]        # 候选人最新回答
    final_verdict:       Optional[str]        # Oracle Judge 输出
    final_answer:        Optional[str]        # 对外暴露的最终回复


# ---------------------------------------------------------------------------
# 2. LLM 单例
# ---------------------------------------------------------------------------

_llm: ChatOpenAI | None = None


def get_llm() -> ChatOpenAI:
    global _llm
    if _llm is None:
        _llm = ChatOpenAI(
            model=settings.tongyi_model,
            temperature=settings.tongyi_temperature,
            max_tokens=settings.tongyi_max_tokens,
            api_key=settings.tongyi_api_key,
            base_url=settings.tongyi_base_url,
        )
    return _llm


# ---------------------------------------------------------------------------
# 3. 节点
# ---------------------------------------------------------------------------

async def ingestion_node(state: InterviewState) -> dict:
    """调用 Ingestion Agent 提取简历 DNA。"""
    if state.get("candidate_dna"):
        return {}  # 已提取，跳过（session 复用）

    resume = state.get("resume_text") or next(
        (m.content for m in reversed(state["messages"]) if isinstance(m, HumanMessage)),
        "",
    )

    dna = await ingestion_agent.ainvoke({"resume_text": resume})
    return {
        "candidate_dna": dna,
        "messages": [AIMessage(content=f"[Ingestion] DNA 提取完成")],
    }


async def battlefield_node(state: InterviewState) -> dict:
    """调用 Battlefield Agent 渲染私有战场。"""
    if state.get("battlefield_json"):
        return {}

    dna = state.get("candidate_dna", "")
    battlefield = await battlefield_agent.ainvoke({"candidate_dna": dna})
    return {
        "battlefield_json": battlefield,
        "messages": [AIMessage(content=f"[Battlefield] 战场渲染完成")],
    }


async def xrag_node(state: InterviewState) -> dict:
    """
    X-RAG 节点：对候选人回答进行代码 Diff 绞肉机分析。
    首轮：使用 battlefield 中的第一个 ambush_question 作为候选人回答的触发问题。
    后续轮：使用上一轮 X-RAG 输出的 next_attack_vector.question 作为追问。
    """
    dna = state.get("candidate_dna", "")
    battlefield = state.get("battlefield_json", "")
    xrag_rounds = state.get("xrag_rounds", [])
    current_round = state.get("current_xrag_round", 0)

    # 确定本轮候选人回答（实际场景中由 API 传入，此处用占位符触发流程）
    candidate_response = state.get("candidate_response") or (
        "[候选人尚未作答 — 请通过 /interview/respond 提交回答]"
    )

    context = json.dumps({
        "dna": dna,
        "battlefield": battlefield,
        "candidate_response": candidate_response,
        "round": current_round + 1,
        "previous_xrag_rounds": xrag_rounds,
    }, ensure_ascii=False)

    xrag_result = await xrag_agent.ainvoke({"context": context})

    return {
        "xrag_rounds": xrag_rounds + [xrag_result],
        "current_xrag_round": current_round + 1,
        "candidate_response": None,  # 清空，等待下一轮输入
        "messages": [AIMessage(content=f"[X-RAG Round {current_round + 1}] 分析完成")],
    }


async def oracle_judge_node(state: InterviewState) -> dict:
    """调用 Oracle Judge Agent 生成最终评分。"""
    transcript = json.dumps({
        "dna": state.get("candidate_dna", ""),
        "battlefield": state.get("battlefield_json", ""),
        "xrag_rounds": state.get("xrag_rounds", []),
    }, ensure_ascii=False)

    verdict = await oracle_judge_agent.ainvoke({"transcript": transcript})

    return {
        "final_verdict": verdict,
        "final_answer": verdict,
        "messages": [AIMessage(content=verdict)],
    }


# ---------------------------------------------------------------------------
# 4. 条件路由
# ---------------------------------------------------------------------------

def route_after_xrag(state: InterviewState) -> str:
    """X-RAG 后路由：未达最大轮次且有新追问则继续，否则进入 Oracle Judge。"""
    current_round = state.get("current_xrag_round", 0)
    if current_round < MAX_XRAG_ROUNDS:
        return "xrag"
    return "oracle_judge"


# ---------------------------------------------------------------------------
# 5. 构建 Graph
# ---------------------------------------------------------------------------

def _build_graph_schema() -> StateGraph:
    g = StateGraph(InterviewState)

    g.add_node("ingestion",         ingestion_node)
    g.add_node("log_ingestion",     log_after_ingestion_node)
    g.add_node("battlefield",       battlefield_node)
    g.add_node("log_battlefield",   log_after_battlefield_node)
    g.add_node("xrag",              xrag_node)
    g.add_node("log_xrag",          log_after_xrag_node)
    g.add_node("oracle_judge",      oracle_judge_node)
    g.add_node("log_oracle_judge",  log_after_oracle_judge_node)

    g.add_edge(START,               "ingestion")
    g.add_edge("ingestion",         "log_ingestion")
    g.add_edge("log_ingestion",     "battlefield")
    g.add_edge("battlefield",       "log_battlefield")
    g.add_edge("log_battlefield",   "xrag")
    g.add_edge("xrag",              "log_xrag")

    g.add_conditional_edges(
        "log_xrag",
        route_after_xrag,
        {
            "xrag":         "xrag",
            "oracle_judge": "oracle_judge",
        },
    )

    g.add_edge("oracle_judge",      "log_oracle_judge")
    g.add_edge("log_oracle_judge",  END)

    return g


# ---------------------------------------------------------------------------
# 6. Redis checkpointer 单例 + 编译好的 Agent 单例
# ---------------------------------------------------------------------------

_checkpointer: AsyncRedisSaver | None = None
_agent = None


async def get_checkpointer() -> AsyncRedisSaver:
    global _checkpointer
    if _checkpointer is None:
        redis_client = AsyncRedis.from_url(settings.redis_url)
        _checkpointer = AsyncRedisSaver(
            redis_client=redis_client,
            ttl={"default_ttl": settings.redis_history_ttl_seconds // 60 or 1},
        )
        await _checkpointer.asetup()
    return _checkpointer


async def get_agent():
    global _agent
    if _agent is None:
        checkpointer = await get_checkpointer()
        _agent = _build_graph_schema().compile(checkpointer=checkpointer)
    return _agent
