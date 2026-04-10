"""
ws.py —— WebSocket 实时代码监听端点

端点：
    WS /ws/code/{bank_id}

流程：
    1. 前端连接后发送 {"type": "init", "problem_id": 1}
    2. 前端每隔 N 秒发送 {"type": "snapshot", "problem_id": 1, "code": "..."}
    3. 后端调用 code_monitor_agent 分析快照，若 should_ask=true 则推送追问
    4. 前端收到追问后展示给候选人，候选人回答后发送 {"type": "answer", "question": "...", "answer": "..."}
    5. 前端点击提交时发送 {"type": "submit", "submissions": [...]}，后端关闭连接

WebSocket 消息格式（前端 → 后端）：
    {"type": "init",     "problem_id": <int>}
    {"type": "snapshot", "problem_id": <int>, "code": "<str>"}
    {"type": "answer",   "question": "<str>", "answer": "<str>", "question_type": "<str>", "severity": "<str>"}
    {"type": "submit",   "submissions": [{"problem_id": <int>, "final_code": "<str>", "time_taken_seconds": <int>}]}

WebSocket 消息格式（后端 → 前端）：
    {"type": "question", "question": "<str>", "question_type": "<str>", "target_line": <int|null>, "severity": "<str>"}
    {"type": "ack",      "message": "<str>"}
    {"type": "done",     "message": "submitted"}
    {"type": "error",    "message": "<str>"}
"""

import json
import re

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.service.ai_service import monitor_code

ws_router = APIRouter()

# bank_id → session 数据（内存，生产环境换 Redis）
# 结构：{
#   "profile": {...},
#   "problems": [...],
#   "raw_bank": "...",
#   "qa_transcript": [],          ← WebSocket 追问记录
#   "submissions": [],            ← 最终代码提交
#   "last_code": {},              ← {problem_id: last_code_snapshot}
#   "last_question_time": {},     ← {problem_id: timestamp}
# }
# 注意：_bank_cache 在 routes.py 中定义，ws.py 通过 import 共享
from app.api.v1.routes import _bank_cache


@ws_router.websocket("/ws/code/{bank_id}")
async def code_monitor_ws(websocket: WebSocket, bank_id: str):
    """
    WebSocket 实时代码监听。
    候选人在前端 Python 编辑器中编写代码，后端实时分析并追问。
    """
    await websocket.accept()

    cached = _bank_cache.get(bank_id)
    if not cached:
        await websocket.send_json({
            "type": "error",
            "message": f"bank_id '{bank_id}' 不存在或已过期，请重新提交简历",
        })
        await websocket.close()
        return

    # 初始化 session 扩展字段
    if "qa_transcript" not in cached:
        cached["qa_transcript"] = []
    if "submissions" not in cached:
        cached["submissions"] = []
    if "last_code" not in cached:
        cached["last_code"] = {}

    # 解析题目列表
    problems_raw = cached.get("raw_bank", "")
    problems = []
    try:
        m = re.search(r"\{.*\}", problems_raw, re.DOTALL)
        bank_data = json.loads(m.group() if m else problems_raw)
        problems = bank_data.get("problems", [])
    except Exception:
        pass

    await websocket.send_json({"type": "ack", "message": "连接成功，开始编程面试"})

    try:
        while True:
            raw = await websocket.receive_text()
            try:
                msg = json.loads(raw)
            except Exception:
                await websocket.send_json({"type": "error", "message": "消息格式错误，需要 JSON"})
                continue

            msg_type = msg.get("type")

            # ── init：候选人选择题目 ──────────────────────────────────────────
            if msg_type == "init":
                problem_id = msg.get("problem_id", 1)
                problem = next((p for p in problems if p.get("id") == problem_id), None)
                if problem:
                    await websocket.send_json({
                        "type": "ack",
                        "message": f"题目 {problem_id} 已加载：{problem.get('title', '')}",
                    })
                else:
                    await websocket.send_json({"type": "error", "message": f"题目 {problem_id} 不存在"})

            # ── snapshot：代码快照，触发 monitor agent ────────────────────────
            elif msg_type == "snapshot":
                problem_id = msg.get("problem_id", 1)
                current_code = msg.get("code", "")
                elapsed = msg.get("elapsed_seconds", 0)

                problem = next((p for p in problems if p.get("id") == problem_id), {})
                prev_qa = [q for q in cached["qa_transcript"] if q.get("problem_id") == problem_id]
                prev_questions = [q["question"] for q in prev_qa]
                prev_answers   = [q.get("answer", "") for q in prev_qa]

                snapshot = {
                    "problem_id":          problem_id,
                    "problem_description": problem.get("description", ""),
                    "current_code":        current_code,
                    "previous_questions":  prev_questions,
                    "previous_answers":    prev_answers,
                    "elapsed_seconds":     elapsed,
                }

                monitor_raw = await monitor_code(snapshot)

                # 解析 monitor agent 输出
                try:
                    m = re.search(r"\{.*\}", monitor_raw, re.DOTALL)
                    monitor_data = json.loads(m.group() if m else monitor_raw)
                except Exception:
                    monitor_data = {"should_ask": False}

                if monitor_data.get("should_ask"):
                    question_text = monitor_data.get("question", "")
                    # 记录追问（等待候选人回答）
                    cached["qa_transcript"].append({
                        "problem_id":    problem_id,
                        "question":      question_text,
                        "answer":        "",          # 待填充
                        "question_type": monitor_data.get("question_type", ""),
                        "severity":      monitor_data.get("severity", "probe"),
                    })
                    await websocket.send_json({
                        "type":          "question",
                        "question":      question_text,
                        "question_type": monitor_data.get("question_type", ""),
                        "target_line":   monitor_data.get("target_line"),
                        "severity":      monitor_data.get("severity", "probe"),
                    })
                else:
                    # 不追问，静默更新代码快照
                    cached["last_code"][problem_id] = current_code

            # ── answer：候选人回答追问 ────────────────────────────────────────
            elif msg_type == "answer":
                question = msg.get("question", "")
                answer   = msg.get("answer", "")
                # 找到最近一条未回答的同问题记录并填充答案
                for qa in reversed(cached["qa_transcript"]):
                    if qa["question"] == question and qa["answer"] == "":
                        qa["answer"]        = answer
                        qa["question_type"] = msg.get("question_type", qa.get("question_type", ""))
                        qa["severity"]      = msg.get("severity", qa.get("severity", "probe"))
                        break
                await websocket.send_json({"type": "ack", "message": "回答已记录"})

            # ── submit：候选人提交最终代码 ────────────────────────────────────
            elif msg_type == "submit":
                submissions = msg.get("submissions", [])
                cached["submissions"] = submissions
                await websocket.send_json({"type": "done", "message": "代码已提交，请调用 /interview/evaluate 获取评估结果"})
                break

            else:
                await websocket.send_json({"type": "error", "message": f"未知消息类型：{msg_type}"})

    except WebSocketDisconnect:
        pass
