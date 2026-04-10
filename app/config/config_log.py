"""
config_log.py —— 面试流水线控制台日志节点

所有 log 节点均为纯副作用（返回空 {}），不修改 InterviewState。

对外暴露：
    log_after_ingestion_node
    log_after_battlefield_node
    log_after_xrag_node
    log_after_oracle_judge_node
"""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.config.config_ai import InterviewState


def _divider(title: str) -> None:
    print(f"\n{'='*60}")
    print(f"  {title}")
    print(f"{'='*60}")


async def log_after_ingestion_node(state: "InterviewState") -> dict:
    _divider("INGESTION  ·  简历 DNA 提取")
    dna = state.get("candidate_dna") or "(empty)"
    preview = dna[:300] + ("..." if len(dna) > 300 else "")
    print(f"\n  [DNA]\n    {preview}")
    return {}


async def log_after_battlefield_node(state: "InterviewState") -> dict:
    _divider("BATTLEFIELD  ·  战场渲染")
    bf = state.get("battlefield_json") or "(empty)"
    preview = bf[:300] + ("..." if len(bf) > 300 else "")
    print(f"\n  [Battlefield]\n    {preview}")
    return {}


async def log_after_xrag_node(state: "InterviewState") -> dict:
    round_num = state.get("current_xrag_round", 0)
    _divider(f"X-RAG  ·  Round {round_num}")
    rounds = state.get("xrag_rounds", [])
    if rounds:
        latest = rounds[-1]
        preview = latest[:300] + ("..." if len(latest) > 300 else "")
        print(f"\n  [X-RAG Result]\n    {preview}")
    return {}


async def log_after_oracle_judge_node(state: "InterviewState") -> dict:
    _divider("ORACLE JUDGE  ·  最终评分")
    verdict = state.get("final_verdict") or "(empty)"
    preview = verdict[:400] + ("..." if len(verdict) > 400 else "")
    print(f"\n  [Verdict]\n    {preview}")
    print(f"\n{'='*60}\n")
    return {}


# Keep old names as no-ops for any residual imports
async def log_after_plan_node(state) -> dict: return {}
async def log_after_reason_node(state) -> dict: return {}
async def log_after_guardrail_node(state) -> dict: return {}
async def log_after_skill_node(state) -> dict: return {}
async def log_after_subagent_node(state) -> dict: return {}
async def log_after_reflect_node(state) -> dict: return {}
async def log_after_finalize_node(state) -> dict: return {}
