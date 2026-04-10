import uuid
from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import DateTime, Float, Integer, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.pgvector_db import PGBase

# 向量维度：20 维能力评估分数（每维 0-100）
ABILITY_VECTOR_DIM = 20


class CandidateVector(PGBase):
    """
    候选人能力向量表。

    每位候选人一条记录，向量由 20 维能力评估分数归一化后构成：
        [language_proficiency, framework_depth, algorithm_thinking, ...]
    顺序与 _DIMENSION_ORDER 保持一致，便于余弦相似度检索。
    """
    __tablename__ = "candidate_vectors"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    candidate_name:      Mapped[str]   = mapped_column(Text, nullable=False, index=True)
    bank_id:             Mapped[str]   = mapped_column(Text, nullable=False, index=True)
    overall_score:       Mapped[float] = mapped_column(Float, nullable=False)
    hire_recommendation: Mapped[str]   = mapped_column(Text, nullable=False)

    # 20 维能力向量（分数归一化到 [0, 1]）
    ability_vector: Mapped[list] = mapped_column(
        Vector(ABILITY_VECTOR_DIM), nullable=False
    )

    # 完整评估结果快照
    eval_snapshot: Mapped[dict | None] = mapped_column(JSONB, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
