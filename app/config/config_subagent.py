"""
config_subagent.py —— 面试模拟系统四核心 Agent

流水线顺序：
    Ingestion Agent  → 简历 DNA 提取
    Battlefield Agent → 私有战场渲染
    X-RAG Agent      → 代码 Diff 绞肉机
    Oracle Judge Agent → 神谕评分确权

每个 Agent 封装为 @tool 供主 LangGraph 图调用。
"""

import json

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.tools import tool
from langgraph.prebuilt import create_react_agent

from app.config.config_skills import read_file, write_file
from app.config.interview_prompts import (
    INGESTION_SYSTEM_PROMPT,
    BATTLEFIELD_SYSTEM_PROMPT,
    XRAG_SYSTEM_PROMPT,
    ORACLE_JUDGE_SYSTEM_PROMPT,
    CODE_QUESTION_SYSTEM_PROMPT,
    CODE_MONITOR_SYSTEM_PROMPT,
    EVALUATION_SYSTEM_PROMPT,
)
from app.core.config import settings

_FILE_TOOLS = [read_file, write_file]


def _build_llm(temperature: float | None = None):
    from langchain_openai import ChatOpenAI
    return ChatOpenAI(
        model=settings.tongyi_model,
        temperature=temperature if temperature is not None else settings.tongyi_temperature,
        max_tokens=settings.tongyi_max_tokens,
        api_key=settings.tongyi_api_key,
        base_url=settings.tongyi_base_url,
    )


# ---------------------------------------------------------------------------
# Agent 1: Ingestion Agent —— 简历 DNA 提取
# ---------------------------------------------------------------------------

@tool
async def ingestion_agent(resume_text: str) -> str:
    """
    简历 DNA 提取 Agent。
    输入：候选人简历原文（纯文本）。
    输出：结构化 DNA JSON，包含技术栈、可信度评估、攻击面。
    """
    agent = create_react_agent(model=_build_llm(temperature=0.0), tools=_FILE_TOOLS)
    result = await agent.ainvoke({"messages": [
        SystemMessage(content=INGESTION_SYSTEM_PROMPT),
        HumanMessage(content=f"RESUME_INPUT:\n{resume_text}"),
    ]})
    return result["messages"][-1].content


# ---------------------------------------------------------------------------
# Agent 2: Battlefield Agent —— 私有战场渲染
# ---------------------------------------------------------------------------

@tool
async def battlefield_agent(candidate_dna: str) -> str:
    """
    战场渲染 Agent。
    输入：Ingestion Agent 输出的候选人 DNA JSON 字符串。
    输出：包含私有框架、事故场景、代码片段、伏击问题的战场 JSON。
    """
    agent = create_react_agent(model=_build_llm(temperature=0.9), tools=_FILE_TOOLS)
    result = await agent.ainvoke({"messages": [
        SystemMessage(content=BATTLEFIELD_SYSTEM_PROMPT),
        HumanMessage(content=f"CANDIDATE_DNA:\n{candidate_dna}"),
    ]})
    return result["messages"][-1].content


# ---------------------------------------------------------------------------
# Agent 3: X-RAG Agent —— 代码 Diff 绞肉机
# ---------------------------------------------------------------------------

@tool
async def xrag_agent(context: str) -> str:
    """
    X-RAG 代码审讯 Agent。
    输入：JSON 字符串，包含字段：
        - battlefield: 战场 JSON 字符串
        - candidate_response: 候选人对当前问题的回答
        - dna: 候选人 DNA JSON 字符串
    输出：漏洞图谱、异常检测、下一轮攻击向量、可信度评分 JSON。
    """
    agent = create_react_agent(model=_build_llm(temperature=0.2), tools=_FILE_TOOLS)
    result = await agent.ainvoke({"messages": [
        SystemMessage(content=XRAG_SYSTEM_PROMPT),
        HumanMessage(content=f"INTERROGATION_CONTEXT:\n{context}"),
    ]})
    return result["messages"][-1].content


# ---------------------------------------------------------------------------
# Agent 4: Oracle Judge Agent —— 神谕评分确权
# ---------------------------------------------------------------------------

@tool
async def oracle_judge_agent(transcript: str) -> str:
    """
    神谕评分 Agent。
    输入：完整面试记录 JSON 字符串，包含：
        - dna: 候选人 DNA
        - battlefield: 战场配置
        - xrag_rounds: 所有 X-RAG 轮次结果列表
    输出：最终评分 JSON，含 1024 维向量、各维度评分、录用建议。
    """
    agent = create_react_agent(model=_build_llm(temperature=0.0), tools=_FILE_TOOLS)
    result = await agent.ainvoke({"messages": [
        SystemMessage(content=ORACLE_JUDGE_SYSTEM_PROMPT),
        HumanMessage(content=f"INTERVIEW_TRANSCRIPT:\n{transcript}"),
    ]})
    return result["messages"][-1].content


# ---------------------------------------------------------------------------
# Agent 5: CodeQuestion Agent —— Python 代码题生成（1-3 题）
# ---------------------------------------------------------------------------

@tool
async def code_question_agent(candidate_profile: str) -> str:
    """
    Python 代码题生成 Agent。
    输入：候选人结构化档案 JSON 字符串（姓名、学校、技能等字段）。
    输出：1-3 道个性化 Python 编程题 JSON，含 starter_code 和隐藏测试用例。
    """
    agent = create_react_agent(model=_build_llm(temperature=0.7), tools=_FILE_TOOLS)
    result = await agent.ainvoke({"messages": [
        SystemMessage(content=CODE_QUESTION_SYSTEM_PROMPT),
        HumanMessage(content=f"CANDIDATE_PROFILE:\n{candidate_profile}"),
    ]})
    return result["messages"][-1].content


# ---------------------------------------------------------------------------
# Agent 6: CodeMonitor Agent —— WebSocket 实时代码审讯
# ---------------------------------------------------------------------------

@tool
async def code_monitor_agent(snapshot: str) -> str:
    """
    实时代码监听 Agent（WebSocket 场景）。
    输入：JSON 字符串，包含字段：
        - problem_id: 题目 ID
        - problem_description: 题目描述
        - current_code: 候选人当前代码快照
        - previous_questions: 已问过的问题列表
        - previous_answers: 候选人的历史回答列表
        - elapsed_seconds: 已用时间
    输出：是否追问、追问内容、问题类型、目标行号的 JSON。
    """
    agent = create_react_agent(model=_build_llm(temperature=0.3), tools=_FILE_TOOLS)
    result = await agent.ainvoke({"messages": [
        SystemMessage(content=CODE_MONITOR_SYSTEM_PROMPT),
        HumanMessage(content=f"CODE_SNAPSHOT:\n{snapshot}"),
    ]})
    return result["messages"][-1].content


# ---------------------------------------------------------------------------
# Agent 7: Evaluation Agent —— 代码 + Q&A 综合 20 维能力评估
# ---------------------------------------------------------------------------

@tool
async def evaluation_agent(payload: str) -> str:
    """
    20 维能力评估 Agent（代码 + Q&A 综合）。
    输入：JSON 字符串，包含字段：
        - candidate_profile: 候选人档案
        - problems: 题目列表
        - submissions: 候选人最终代码提交列表
        - qa_transcript: WebSocket Q&A 完整记录
    输出：20 维能力评价 JSON，含总分、录用建议、代码分析、Q&A 分析。
    """
    agent = create_react_agent(model=_build_llm(temperature=0.0), tools=_FILE_TOOLS)
    result = await agent.ainvoke({"messages": [
        SystemMessage(content=EVALUATION_SYSTEM_PROMPT),
        HumanMessage(content=f"EVALUATION_PAYLOAD:\n{payload}"),
    ]})
    return result["messages"][-1].content


# 挂载到主 Agent 的 subagent 列表
SUBAGENTS: list = [
    ingestion_agent,
    battlefield_agent,
    xrag_agent,
    oracle_judge_agent,
    code_question_agent,
    code_monitor_agent,
    evaluation_agent,
]
