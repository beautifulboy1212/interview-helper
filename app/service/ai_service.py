"""
ai_service.py —— AI 业务服务层

对外暴露：
    chat()                      单轮对话（直接调 LLM）
    stream_chat()               流式对话（直接调 LLM）
    run_interview()             面试流水线完整执行，返回 Oracle Judge 最终评分 JSON
    submit_response()           候选人提交回答，触发下一轮 X-RAG（多轮面试场景）
    generate_code_questions()   根据候选人档案生成 1-3 道 Python 代码题
    monitor_code()              WebSocket 实时代码监听，返回追问 JSON
    evaluate_code_submission()  根据代码提交 + Q&A 记录生成 20 维能力评估
    run_agent()                 保留兼容，内部调用 run_interview
"""

from langchain_core.messages import HumanMessage, SystemMessage

from app.config.config_ai import get_agent, get_llm
from app.config.config_subagent import code_question_agent, code_monitor_agent, evaluation_agent


# ---------------------------------------------------------------------------
# 直接 LLM 对话
# ---------------------------------------------------------------------------

async def chat(user_message: str) -> str:
    llm = get_llm()
    response = await llm.ainvoke([HumanMessage(content=user_message)])
    return response.content or ""


async def stream_chat(
    user_message: str,
    *,
    system_message: str = "You are a helpful assistant.",
):
    llm = get_llm()
    messages = [
        SystemMessage(content=system_message),
        HumanMessage(content=user_message),
    ]
    async for chunk in llm.astream(messages):
        if chunk.content:
            yield chunk.content


# ---------------------------------------------------------------------------
# 面试流水线
# ---------------------------------------------------------------------------

async def run_interview(resume_text: str, *, session_id: str | None = None) -> str:
    """
    完整面试流水线：Ingestion → Battlefield → X-RAG × N → Oracle Judge。
    返回 Oracle Judge 最终评分 JSON 字符串。

    session_id 传入时启用 Redis 记忆，可跨请求续接状态。
    """
    agent = await get_agent()
    config = {"configurable": {"thread_id": session_id}} if session_id else {}

    input_state = {
        "messages": [HumanMessage(content=resume_text)],
        "resume_text": resume_text,
        "candidate_dna": None,
        "battlefield_json": None,
        "xrag_rounds": [],
        "current_xrag_round": 0,
        "candidate_response": None,
        "final_verdict": None,
        "final_answer": None,
    }

    result = await agent.ainvoke(input_state, config=config)
    return result.get("final_verdict") or result.get("final_answer") or result["messages"][-1].content


async def submit_response(
    candidate_response: str,
    *,
    session_id: str,
) -> str:
    """
    候选人提交回答，触发下一轮 X-RAG 追问（需要 session_id 续接状态）。
    返回本轮 X-RAG 分析 JSON 或最终 Oracle Judge 评分。
    """
    agent = await get_agent()
    config = {"configurable": {"thread_id": session_id}}

    input_state = {
        "messages": [HumanMessage(content=candidate_response)],
        "candidate_response": candidate_response,
    }

    result = await agent.ainvoke(input_state, config=config)
    return result.get("final_verdict") or result.get("final_answer") or result["messages"][-1].content


# ---------------------------------------------------------------------------
# 兼容旧接口
# ---------------------------------------------------------------------------

async def run_agent(user_message: str, *, session_id: str | None = None) -> str:
    """兼容旧路由，将 user_message 作为简历文本传入面试流水线。"""
    return await run_interview(user_message, session_id=session_id)


async def stream_agent(user_message: str, *, session_id: str | None = None):
    """流式版本：逐步 yield 各节点完成事件。"""
    agent = await get_agent()
    config = {"configurable": {"thread_id": session_id}} if session_id else {}

    input_state = {
        "messages": [HumanMessage(content=user_message)],
        "resume_text": user_message,
        "candidate_dna": None,
        "battlefield_json": None,
        "xrag_rounds": [],
        "current_xrag_round": 0,
        "candidate_response": None,
        "final_verdict": None,
        "final_answer": None,
    }

    async for event in agent.astream(input_state, config=config, stream_mode="values"):
        if event.get("candidate_dna") and not event.get("battlefield_json"):
            yield "[Ingestion 完成] DNA 提取成功"
        elif event.get("battlefield_json") and not event.get("xrag_rounds"):
            yield "[Battlefield 完成] 战场渲染成功"
        elif event.get("xrag_rounds"):
            round_num = event.get("current_xrag_round", 0)
            yield f"[X-RAG Round {round_num} 完成]"
        if event.get("final_verdict"):
            yield event["final_verdict"]


# ---------------------------------------------------------------------------
# 题库生成 & 能力评估（直接调用 subagent，不走 LangGraph 图）
# ---------------------------------------------------------------------------

async def generate_code_questions(candidate_profile: dict) -> str:
    """
    根据候选人档案生成 1-3 道 Python 代码题。
    返回题目 JSON 字符串（含 starter_code 和隐藏测试用例）。
    """
    import json
    profile_str = json.dumps(candidate_profile, ensure_ascii=False)
    return await code_question_agent.ainvoke({"candidate_profile": profile_str})


async def monitor_code(snapshot: dict) -> str:
    """
    WebSocket 实时代码监听，分析当前代码快照并决定是否追问。
    snapshot 包含：problem_id / problem_description / current_code /
                   previous_questions / previous_answers / elapsed_seconds
    返回追问 JSON 字符串。
    """
    import json
    return await code_monitor_agent.ainvoke({"snapshot": json.dumps(snapshot, ensure_ascii=False)})


async def evaluate_code_submission(
    candidate_profile: dict,
    problems: list,
    submissions: list,
    qa_transcript: list,
) -> str:
    """
    根据代码提交 + Q&A 记录生成 20 维能力评估。
    submissions: [{"problem_id": 1, "final_code": "...", "passed_hidden_tests": null, "time_taken_seconds": 300}]
    qa_transcript: [{"question": "...", "answer": "...", "question_type": "...", "severity": "..."}]
    返回评估 JSON 字符串。
    """
    import json
    payload = json.dumps({
        "candidate_profile": candidate_profile,
        "problems":          problems,
        "submissions":       submissions,
        "qa_transcript":     qa_transcript,
    }, ensure_ascii=False)
    return await evaluation_agent.ainvoke({"payload": payload})


# ---------------------------------------------------------------------------
# 兼容旧接口（选择题版本，保留供旧路由使用）
# ---------------------------------------------------------------------------

async def generate_question_bank(candidate_profile: dict) -> str:
    """兼容旧接口，内部调用 code_question_agent。"""
    return await generate_code_questions(candidate_profile)


async def evaluate_answers(
    candidate_profile: dict,
    question_bank: str,
    answers: list,
) -> str:
    """兼容旧接口，将选择题答案转为 code submission 格式后调用 evaluation_agent。"""
    import json
    payload = json.dumps({
        "candidate_profile": candidate_profile,
        "problems":          [],
        "submissions":       [],
        "qa_transcript":     [{"question": f"Q{a['question_id']}", "answer": a["selected"],
                               "question_type": "correctness", "severity": "probe"}
                              for a in answers],
    }, ensure_ascii=False)
    return await evaluation_agent.ainvoke({"payload": payload})
