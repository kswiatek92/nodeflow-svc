import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel


class CreateNodePayload(BaseModel):
    name: str
    node_type: str
    config: dict[str, Any]


class UpdateNodeConfigPayload(BaseModel):
    config: dict[str, Any]


class NodeResponse(BaseModel):
    id: uuid.UUID
    pipeline_id: uuid.UUID
    name: str
    node_type: str
    config: dict[str, Any]
    config_hash: str
    effective_hash: str
    created_at: datetime

    model_config = {"from_attributes": True}
