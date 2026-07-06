import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel


class NodeResultResponse(BaseModel):
    id: uuid.UUID
    node_id: uuid.UUID
    pipeline_id: uuid.UUID
    result_data: dict[str, Any]
    input_hash: str
    computed_at: datetime

    model_config = {"from_attributes": True}
