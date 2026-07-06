import uuid

from sqlalchemy import ForeignKey, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class Edge(Base):
    __tablename__ = "edges"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    pipeline_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("pipelines.id"), nullable=False
    )
    from_node_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("nodes.id"), nullable=False
    )
    to_node_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("nodes.id"), nullable=False
    )

    pipeline = relationship("Pipeline", back_populates="edges", lazy="select")
    from_node = relationship("Node", foreign_keys=[from_node_id], lazy="select")
    to_node = relationship("Node", foreign_keys=[to_node_id], lazy="select")
