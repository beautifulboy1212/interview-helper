"""
service/talent_service.py —— 人才检索服务层

对外暴露：
    search_talents_by_vector(pg, query_vector, top_k, min_score)
        根据 20 维能力期望向量检索最匹配的候选人
"""

from typing import Any, Dict, List

from sqlalchemy.ext.asyncio import AsyncSession

from app.crud.candidate_vector import search_similar


async def search_talents_by_vector(
    pg: AsyncSession,
    query_vector: List[float],
    top_k: int = 3,
    min_score: float = 0.0,
) -> Dict[str, Any]:
    """
    根据 20 维能力期望向量（0-100 分数）检索最匹配的候选人。

    参数：
        query_vector: 20 维能力期望分数（0-100），顺序与评估维度一致
        top_k: 返回候选人数量，默认 3
        min_score: 最低相似度阈值（0-1），默认 0

    返回：
        {
            "total": int,
            "candidates": [
                {
                    "candidate_name": str,
                    "bank_id": str,
                    "overall_score": float,
                    "hire_recommendation": str,
                    "cosine_similarity": float,
                    "created_at": str,
                },
                ...
            ]
        }
    """
    # 归一化到 [0, 1]（pgvector 存的是归一化后的向量）
    normalized_vector = [v / 100.0 for v in query_vector]

    results = await search_similar(
        pg,
        query_vector=normalized_vector,
        top_k=top_k,
        min_score=min_score,
    )

    return {"total": len(results), "candidates": results}
