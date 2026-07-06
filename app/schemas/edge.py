import uuid

from pydantic import BaseModel


class CreateEdgePayload(BaseModel):
    from_node_id: uuid.UUID
    to_node_id: uuid.UUID


class EdgeResponse(BaseModel):
    id: uuid.UUID
    pipeline_id: uuid.UUID
    from_node_id: uuid.UUID
    to_node_id: uuid.UUID

    model_config = {"from_attributes": True}
