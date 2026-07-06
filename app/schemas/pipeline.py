import uuid
from datetime import datetime

from pydantic import BaseModel


class CreatePipelinePayload(BaseModel):
    name: str


class PipelineResponse(BaseModel):
    id: uuid.UUID
    name: str
    created_at: datetime

    model_config = {"from_attributes": True}
