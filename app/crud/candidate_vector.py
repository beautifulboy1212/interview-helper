"""
crud/candidate_vector.py —— candidate_vectors 表操作

对外暴露：
    upsert_candidate_vector(pg, candidate_name, bank_id, eval_data)
        从 Evaluation Agent 输出构建 20 维向量并写入 pgvector
    search_similar(pg, query_vector, top_k, min_score)
        余弦相似度检索最相近的候选人
    get_by_candidate(pg, candidate_name)
        查询某候选人的所有向量记录
    delete_by_bank(pg, bank_id)
        按 bank_id 删除记录
"""

import uuid
from typing import Any, Dict, List, Optional

from pgvector.sqlalchemy import Vector
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.candidate_vector import CandidateVector, ABILITY_VECTOR_DIM

# 20 维顺序必须与 Evaluation Agent 输出的 dimensions 键顺序一致
_DIMENSION_ORDER: List[str] = [
    "language_proficiency",
    "framework_depth",
    "algorithm_thinking",
    "system_design_sense",
    "database_mastery",
    "security_awareness",
    "concurrency_understanding",
    "debugging_instinct",
    "architecture_vision",
    "devops_literacy",
    "performance_sensitivity",
    "error_handling_discipline",
    "api_design_intuition",
    "testing_maturity",
    "cloud_native_fluency",
    "data_modeling_skill",
    "cross_domain_synthesis",
    "trap_resistance",
    "knowledge_consistency",
    "seniority_alignment",
]


def _build_vector(dimensions: Dict[str, Any]) -> List[float]:
    """
    从 dimensions 字典提取 20 维分数，归一化到 [0, 1]。
    缺失维度补 0.0，保证向量维度固定为 ABILITY_VECTOR_DIM。
    """
    vec = []
    for dim in _DIMENSION_ORDER:
        dim_data = dimensions.get(dim, {})
        raw_score = dim_data.get("score", 0) if isinstance(dim_data, dict) else 0
        vec.append(round(float(raw_score) / 100.0, 6))
    # 防御性截断/补齐
    vec = vec[:ABILITY_VECTOR_DIM]
    while len(vec) < ABILITY_VECTOR_DIM:
        vec.append(0.0)
    return vec


async def upsert_candidate_vector(
    pg: AsyncSession,
    candidate_name: str,
    bank_id: str,
    eval_data: Dict[str, Any],
) -> CandidateVector:
    """
    将 Evaluation Agent 输出写入 pgvector。
    同一 bank_id 已存在则更新，否则插入。
    返回写入后的 CandidateVector 对象。
    """
    dimensions = eval_data.get("dimensions", {})
    overall_score = float(eval_data.get("overall_score", 0))
    hire_recommendation = eval_data.get("hire_recommendation", "")
    ability_vector = _build_vector(dimensions)

    # 查是否已存在
    result = await pg.execute(
        select(CandidateVector).where(CandidateVector.bank_id == bank_id)
    )
    existing = result.scalar_one_or_none()

    if existing:
        existing.ability_vector    = ability_vector
        existing.overall_score     = overall_score
        existing.hire_recommendation = hire_recommendation
        existing.eval_snapshot     = eval_data
        await pg.flush()
        await pg.refresh(existing)
        return existing

    record = CandidateVector(
        id=uuid.uuid4(),
        candidate_name=candidate_name,
        bank_id=bank_id,
        overall_score=overall_score,
        hire_recommendation=hire_recommendation,
        ability_vector=ability_vector,
        eval_snapshot=eval_data,
    )
    pg.add(record)
    await pg.flush()
    await pg.refresh(record)
    return record


async def search_similar(
    pg: AsyncSession,
    query_vector: List[float],
    *,
    top_k: int = 5,
    min_score: float = 0.0,
) -> List[Dict[str, Any]]:
    """
    余弦相似度检索最相近的候选人。
    返回列表，每项包含 candidate_name / bank_id / overall_score /
    hire_recommendation / cosine_similarity。
    """
    # pgvector 余弦距离算子 <=> ，相似度 = 1 - 距离
    stmt = (
        select(
            CandidateVector,
            (1 - CandidateVector.ability_vector.cosine_distance(query_vector)).label(
                "cosine_similarity"
            ),
        )
        .order_by(CandidateVector.ability_vector.cosine_distance(query_vector))
        .limit(top_k)
    )
    result = await pg.execute(stmt)
    rows = result.all()

    output = []
    for row, similarity in rows:
        if similarity < min_score:
            continue
        output.append({
            "id":                  str(row.id),
            "candidate_name":      row.candidate_name,
            "bank_id":             row.bank_id,
            "overall_score":       row.overall_score,
            "hire_recommendation": row.hire_recommendation,
            "cosine_similarity":   round(float(similarity), 4),
            "created_at":          row.created_at.isoformat() if row.created_at else None,
        })
    return output


async def get_by_candidate(
    pg: AsyncSession,
    candidate_name: str,
) -> List[CandidateVector]:
    result = await pg.execute(
        select(CandidateVector)
        .where(CandidateVector.candidate_name == candidate_name)
        .order_by(CandidateVector.created_at.desc())
    )
    return list(result.scalars().all())


async def delete_by_bank(
    pg: AsyncSession,
    bank_id: str,
) -> bool:
    result = await pg.execute(
        delete(CandidateVector).where(CandidateVector.bank_id == bank_id)
    )
    return result.rowcount > 0
