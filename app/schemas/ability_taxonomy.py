import uuid
from typing import Any, Dict, Literal, Optional

from pydantic import BaseModel, Field


LayerType = Literal[32, 128, 1024]


class AbilityNodeCreate(BaseModel):
    ability_code: str
    ability_name: str
    layer:        LayerType
    parent_id:    Optional[uuid.UUID] = None
    vector_index: int
    status:       Optional[str] = "active"
    metadata:     Optional[Dict[str, Any]] = None


class AbilityNodeUpdate(BaseModel):
    ability_name: Optional[str] = None
    layer:        Optional[LayerType] = None
    parent_id:    Optional[uuid.UUID] = None
    vector_index: Optional[int] = None
    status:       Optional[str] = None
    metadata:     Optional[Dict[str, Any]] = None


class AbilityNodeOut(BaseModel):
    id:           uuid.UUID
    ability_code: str
    ability_name: str
    layer:        int
    parent_id:    Optional[uuid.UUID]
    vector_index: int
    status:       Optional[str]
    metadata:     Optional[Dict[str, Any]] = Field(None, alias="metadata_")

    model_config = {"from_attributes": True, "populate_by_name": True}
