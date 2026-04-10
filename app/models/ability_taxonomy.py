import uuid

from sqlalchemy import ForeignKey, Integer, SmallInteger, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class AbilityTaxonomyNode(Base):
    __tablename__ = "ability_taxonomy_nodes"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    ability_code: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    ability_name: Mapped[str] = mapped_column(Text, nullable=False)
    # 32=一级能力域 | 128=二级能力项 | 1024=三级能力点
    layer: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ability_taxonomy_nodes.id"), nullable=True
    )
    vector_index: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_: Mapped[dict | None] = mapped_column(
        "metadata", JSONB, nullable=True
    )
