"""
crud/ability_taxonomy.py —— ability_taxonomy_nodes 表增删改查

对外暴露：
    create_node(db, data)               新增能力节点
    get_node(db, node_id)               按 UUID 查单条
    get_node_by_code(db, ability_code)  按 ability_code 查单条
    list_nodes(db, layer, parent_id, status, skip, limit)  列表查询
    update_node(db, node_id, data)      按 UUID 更新
    delete_node(db, node_id)            按 UUID 删除（硬删除）
    upsert_from_evaluation(db, candidate_name, eval_dimensions)
        从 Evaluation Agent 输出的 dimensions 字典批量 upsert 能力节点
"""

import uuid
from typing import Any, Dict, List, Optional

from sqlalchemy import select, update, delete
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ability_taxonomy import AbilityTaxonomyNode
from app.schemas.ability_taxonomy import AbilityNodeCreate, AbilityNodeUpdate


# ---------------------------------------------------------------------------
# 基础 CRUD
# ---------------------------------------------------------------------------

async def create_node(
    db: AsyncSession,
    data: AbilityNodeCreate,
) -> AbilityTaxonomyNode:
    node = AbilityTaxonomyNode(
        id=uuid.uuid4(),
        ability_code=data.ability_code,
        ability_name=data.ability_name,
        layer=data.layer,
        parent_id=data.parent_id,
        vector_index=data.vector_index,
        status=data.status,
        metadata_=data.metadata,
    )
    db.add(node)
    await db.flush()
    await db.refresh(node)
    return node


async def get_node(
    db: AsyncSession,
    node_id: uuid.UUID,
) -> AbilityTaxonomyNode | None:
    result = await db.execute(
        select(AbilityTaxonomyNode).where(AbilityTaxonomyNode.id == node_id)
    )
    return result.scalar_one_or_none()


async def get_node_by_code(
    db: AsyncSession,
    ability_code: str,
) -> AbilityTaxonomyNode | None:
    result = await db.execute(
        select(AbilityTaxonomyNode).where(
            AbilityTaxonomyNode.ability_code == ability_code
        )
    )
    return result.scalar_one_or_none()


async def list_nodes(
    db: AsyncSession,
    *,
    layer: Optional[int] = None,
    parent_id: Optional[uuid.UUID] = None,
    status: Optional[str] = None,
    skip: int = 0,
    limit: int = 100,
) -> List[AbilityTaxonomyNode]:
    stmt = select(AbilityTaxonomyNode)
    if layer is not None:
        stmt = stmt.where(AbilityTaxonomyNode.layer == layer)
    if parent_id is not None:
        stmt = stmt.where(AbilityTaxonomyNode.parent_id == parent_id)
    if status is not None:
        stmt = stmt.where(AbilityTaxonomyNode.status == status)
    stmt = stmt.order_by(AbilityTaxonomyNode.vector_index).offset(skip).limit(limit)
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def update_node(
    db: AsyncSession,
    node_id: uuid.UUID,
    data: AbilityNodeUpdate,
) -> AbilityTaxonomyNode | None:
    values = {k: v for k, v in data.model_dump(exclude_unset=True).items() if v is not None}
    if not values:
        return await get_node(db, node_id)
    # metadata 字段名映射
    if "metadata" in values:
        values["metadata_"] = values.pop("metadata")
    await db.execute(
        update(AbilityTaxonomyNode)
        .where(AbilityTaxonomyNode.id == node_id)
        .values(**values)
    )
    return await get_node(db, node_id)


async def delete_node(
    db: AsyncSession,
    node_id: uuid.UUID,
) -> bool:
    result = await db.execute(
        delete(AbilityTaxonomyNode).where(AbilityTaxonomyNode.id == node_id)
    )
    return result.rowcount > 0


# ---------------------------------------------------------------------------
# 从 Evaluation Agent 输出批量 upsert 能力节点
# ---------------------------------------------------------------------------

# 20 维评估维度 → 能力分类层级映射
# layer 32  = 一级能力域（大类）
# layer 128 = 二级能力项（本函数写入层级）
# layer 1024 = 三级能力点（保留给更细粒度扩展）

_DIMENSION_LAYER_MAP: Dict[str, int] = {
    # 技术基础域 (layer=32 父节点 code: TECH_FOUNDATION)
    "language_proficiency":       128,
    "framework_depth":            128,
    "algorithm_thinking":         128,
    "database_mastery":           128,
    # 系统能力域 (layer=32 父节点 code: SYSTEM_CAPABILITY)
    "system_design_sense":        128,
    "concurrency_understanding":  128,
    "performance_sensitivity":    128,
    "architecture_vision":        128,
    # 工程实践域 (layer=32 父节点 code: ENGINEERING_PRACTICE)
    "security_awareness":         128,
    "debugging_instinct":         128,
    "error_handling_discipline":  128,
    "api_design_intuition":       128,
    "testing_maturity":           128,
    "devops_literacy":            128,
    "cloud_native_fluency":       128,
    "data_modeling_skill":        128,
    # 综合素质域 (layer=32 父节点 code: COMPREHENSIVE_QUALITY)
    "cross_domain_synthesis":     128,
    "trap_resistance":            128,
    "knowledge_consistency":      128,
    "seniority_alignment":        128,
}

_DIMENSION_NAMES: Dict[str, str] = {
    "language_proficiency":       "语言熟练度",
    "framework_depth":            "框架深度",
    "algorithm_thinking":         "算法思维",
    "database_mastery":           "数据库掌握度",
    "system_design_sense":        "系统设计感",
    "concurrency_understanding":  "并发理解",
    "performance_sensitivity":    "性能敏感度",
    "architecture_vision":        "架构视野",
    "security_awareness":         "安全意识",
    "debugging_instinct":         "调试本能",
    "error_handling_discipline":  "错误处理规范",
    "api_design_intuition":       "API 设计直觉",
    "testing_maturity":           "测试成熟度",
    "devops_literacy":            "DevOps 素养",
    "cloud_native_fluency":       "云原生流畅度",
    "data_modeling_skill":        "数据建模能力",
    "cross_domain_synthesis":     "跨域综合能力",
    "trap_resistance":            "陷阱抵抗力",
    "knowledge_consistency":      "知识一致性",
    "seniority_alignment":        "资历匹配度",
}


async def upsert_from_evaluation(
    db: AsyncSession,
    candidate_name: str,
    eval_dimensions: Dict[str, Any],
    overall_score: float = 0.0,
    hire_recommendation: str = "",
) -> List[AbilityTaxonomyNode]:
    """
    将 Evaluation Agent 输出的 dimensions 字典批量写入 ability_taxonomy_nodes。

    每个维度对应一条记录：
        ability_code  = f"{candidate_name}::{dimension_key}"  (唯一键)
        ability_name  = 中文维度名
        layer         = 128（二级能力项）
        vector_index  = 维度分数（0-100 整数）
        status        = hire_recommendation
        metadata      = {score, evidence, gap, candidate_name, overall_score}

    已存在则更新 vector_index / status / metadata，不存在则插入。
    使用 PostgreSQL ON CONFLICT DO UPDATE（upsert）。
    """
    nodes: List[AbilityTaxonomyNode] = []

    for idx, (dim_key, dim_data) in enumerate(eval_dimensions.items()):
        if dim_key not in _DIMENSION_LAYER_MAP:
            continue

        score = int(dim_data.get("score", 0)) if isinstance(dim_data, dict) else 0
        evidence = dim_data.get("evidence", "") if isinstance(dim_data, dict) else ""
        gap = dim_data.get("gap", "") if isinstance(dim_data, dict) else ""

        ability_code = f"{candidate_name}::{dim_key}"
        ability_name = _DIMENSION_NAMES.get(dim_key, dim_key)
        layer = _DIMENSION_LAYER_MAP[dim_key]
        meta = {
            "score":               score,
            "evidence":            evidence,
            "gap":                 gap,
            "candidate_name":      candidate_name,
            "overall_score":       overall_score,
            "hire_recommendation": hire_recommendation,
        }

        stmt = (
            pg_insert(AbilityTaxonomyNode)
            .values(
                id=uuid.uuid4(),
                ability_code=ability_code,
                ability_name=ability_name,
                layer=layer,
                parent_id=None,
                vector_index=score,
                status=hire_recommendation or "evaluated",
                metadata_=meta,
            )
            .on_conflict_do_update(
                index_elements=["ability_code"],
                set_={
                    "vector_index": score,
                    "status":       hire_recommendation or "evaluated",
                    "metadata_":    meta,
                },
            )
            .returning(AbilityTaxonomyNode)
        )
        result = await db.execute(stmt)
        node = result.scalar_one()
        nodes.append(node)

    await db.flush()
    return nodes
