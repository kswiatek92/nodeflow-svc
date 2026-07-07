import hashlib
import json
import os
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.database import AsyncSessionLocal
from app.models.edge import Edge
from app.models.node import Node
from app.models.node_result import NodeResult
from app.models.pipeline import Pipeline
from app.schemas.edge import CreateEdgePayload, EdgeResponse
from app.schemas.node import CreateNodePayload, NodeResponse, UpdateNodeConfigPayload
from app.schemas.node_result import NodeResultResponse
from app.schemas.pipeline import CreatePipelinePayload, PipelineResponse

router = APIRouter(prefix="/pipelines", tags=["pipelines"])


def _compute_hash(config: dict) -> str:
    config_str = json.dumps(config, sort_keys=True)
    return hashlib.sha256(config_str.encode()).hexdigest()


async def _compute_effective_hash(session, node) -> str:
    result = await session.execute(
        select(Edge).where(
            Edge.pipeline_id == node.pipeline_id,
            Edge.to_node_id == node.id,
        )
    )
    parent_ids = [edge.from_node_id for edge in result.scalars().all()]

    if not parent_ids:
        return node.config_hash

    parents_result = await session.execute(
        select(Node).where(Node.id.in_(parent_ids))
    )
    upstream_hashes = sorted(
        parent.effective_hash for parent in parents_result.scalars().all()
    )

    return _compute_hash(
        {"config_hash": node.config_hash, "upstream": upstream_hashes}
    )


async def _get_downstream_nodes(session, pipeline_id, node_id):
    """Get all downstream node IDs via BFS."""
    queue = [node_id]
    visited = {node_id}
    downstream = []

    while queue:
        current = queue.pop(0)
        result = await session.execute(
            select(Edge).where(
                Edge.pipeline_id == pipeline_id,
                Edge.from_node_id == current,
            )
        )
        edges = list(result.scalars().all())

        for edge in edges:
            if edge.to_node_id not in visited:
                downstream.append(edge.to_node_id)
                queue.append(edge.to_node_id)
                visited.add(edge.to_node_id)

    return downstream


async def _propagate_effective_hashes(session, pipeline_id, start_node_id):
    affected = set(
        await _get_downstream_nodes(session, pipeline_id, start_node_id)
    )
    if not affected:
        return

    edges_result = await session.execute(
        select(Edge).where(Edge.pipeline_id == pipeline_id)
    )
    in_degree = {node_id: 0 for node_id in affected}
    children = {node_id: [] for node_id in affected}
    for edge in edges_result.scalars().all():
        if edge.from_node_id in affected and edge.to_node_id in affected:
            in_degree[edge.to_node_id] += 1
            children[edge.from_node_id].append(edge.to_node_id)

    nodes_result = await session.execute(
        select(Node).where(Node.id.in_(affected))
    )
    nodes_by_id = {n.id: n for n in nodes_result.scalars().all()}

    queue = [nid for nid in affected if in_degree[nid] == 0]
    while queue:
        current = queue.pop(0)
        node = nodes_by_id[current]
        node.effective_hash = await _compute_effective_hash(session, node)
        for child in children[current]:
            in_degree[child] -= 1
            if in_degree[child] == 0:
                queue.append(child)


@router.post("", status_code=201, response_model=PipelineResponse)
async def create_pipeline(payload: CreatePipelinePayload):
    async with AsyncSessionLocal() as session:
        pipeline = Pipeline(
            name=payload.name,
            created_at=datetime.now(timezone.utc),
        )
        session.add(pipeline)
        await session.commit()
        await session.refresh(pipeline)
        print(f"Created pipeline {pipeline.id}")
        return pipeline


@router.get("", response_model=list[PipelineResponse])
async def list_pipelines():
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(Pipeline))
        return list(result.scalars().all())


@router.get("/{pipeline_id}", response_model=PipelineResponse)
async def get_pipeline(pipeline_id: uuid.UUID):
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(Pipeline).where(Pipeline.id == pipeline_id)
        )
        pipeline = result.scalar_one_or_none()
        if not pipeline:
            raise HTTPException(status_code=404, detail="Pipeline not found")
        return pipeline


@router.delete("/{pipeline_id}", status_code=204)
async def delete_pipeline(pipeline_id: uuid.UUID):
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(Pipeline).where(Pipeline.id == pipeline_id)
        )
        pipeline = result.scalar_one_or_none()
        if not pipeline:
            raise HTTPException(status_code=404, detail="Pipeline not found")
        await session.delete(pipeline)
        await session.commit()


@router.post(
    "/{pipeline_id}/nodes", status_code=201, response_model=NodeResponse
)
async def create_node(pipeline_id: uuid.UUID, payload: CreateNodePayload):
    async with AsyncSessionLocal() as session:
        max_nodes = int(os.getenv("MAX_NODES_PER_PIPELINE", "100"))
        existing = await session.execute(
            select(Node).where(Node.pipeline_id == pipeline_id)
        )
        if len(list(existing.scalars().all())) >= max_nodes:
            raise HTTPException(
                status_code=400,
                detail=f"Pipeline already has the maximum of {max_nodes} nodes",
            )

        if not payload.config or not isinstance(payload.config, dict):
            raise HTTPException(
                status_code=400,
                detail="Config must be a non-empty dictionary",
            )

        valid_types = ["input", "transform", "output"]
        if payload.node_type not in valid_types:
            raise HTTPException(
                status_code=400,
                detail=f"node_type must be one of {valid_types}",
            )

        config_hash = _compute_hash(payload.config)

        node = Node(
            pipeline_id=pipeline_id,
            name=payload.name,
            node_type=payload.node_type,
            config=payload.config,
            config_hash=config_hash,
            effective_hash=config_hash,
            created_at=datetime.now(timezone.utc),
        )
        session.add(node)

        await session.commit()
        await session.refresh(node)
        print(f"Created node {node.name} ({node.id})")
        return node


@router.get("/{pipeline_id}/nodes")
async def list_nodes(pipeline_id: uuid.UUID):
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(Pipeline).where(Pipeline.id == pipeline_id)
        )
        pipeline = result.scalar_one_or_none()
        if not pipeline:
            raise HTTPException(status_code=404, detail="Pipeline not found")

        nodes_result = await session.execute(
            select(Node).where(Node.pipeline_id == pipeline_id)
        )
        nodes = list(nodes_result.scalars().all())

        nodes_with_edges = []
        for node in nodes:
            edges_result = await session.execute(
                select(Edge).where(Edge.from_node_id == node.id)
            )
            outgoing = list(edges_result.scalars().all())

            nodes_with_edges.append({
                "id": node.id,
                "pipeline_id": node.pipeline_id,
                "name": node.name,
                "node_type": node.node_type,
                "config": node.config,
                "config_hash": node.config_hash,
                "effective_hash": node.effective_hash,
                "created_at": node.created_at.isoformat(),
                "outgoing_edges": [
                    {"to_node_id": str(e.to_node_id)} for e in outgoing
                ],
            })

        return nodes_with_edges


@router.get(
    "/{pipeline_id}/nodes/{node_id}", response_model=NodeResponse
)
async def get_node(pipeline_id: uuid.UUID, node_id: uuid.UUID):
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(Node).where(
                Node.id == node_id, Node.pipeline_id == pipeline_id
            )
        )
        node = result.scalar_one_or_none()
        if not node:
            raise HTTPException(status_code=404, detail="Node not found")
        return node


@router.patch(
    "/{pipeline_id}/nodes/{node_id}", response_model=NodeResponse
)
async def update_node_config(
    pipeline_id: uuid.UUID,
    node_id: uuid.UUID,
    payload: UpdateNodeConfigPayload,
):
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(Node).where(
                Node.id == node_id, Node.pipeline_id == pipeline_id
            )
        )
        node = result.scalar_one_or_none()
        if not node:
            raise HTTPException(status_code=404, detail="Node not found")

        node.config = payload.config
        node.config_hash = _compute_hash(payload.config)
        node.effective_hash = await _compute_effective_hash(session, node)
        await _propagate_effective_hashes(session, pipeline_id, node_id)

        await session.commit()
        await session.refresh(node)
        print(f"Updated config for node {node.name}")
        return node


@router.delete("/{pipeline_id}/nodes/{node_id}", status_code=204)
async def delete_node(pipeline_id: uuid.UUID, node_id: uuid.UUID):
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(Node).where(
                Node.id == node_id, Node.pipeline_id == pipeline_id
            )
        )
        node = result.scalar_one_or_none()
        if not node:
            raise HTTPException(status_code=404, detail="Node not found")
        await session.delete(node)
        await session.commit()
        print(f"Deleted node {node_id}")


@router.post(
    "/{pipeline_id}/edges", status_code=201, response_model=EdgeResponse
)
async def add_edge(pipeline_id: uuid.UUID, payload: CreateEdgePayload):
    async with AsyncSessionLocal() as session:
        max_edges = int(os.getenv("MAX_EDGES_PER_PIPELINE", "200"))
        existing = await session.execute(
            select(Edge).where(Edge.pipeline_id == pipeline_id)
        )
        if len(list(existing.scalars().all())) >= max_edges:
            raise HTTPException(
                status_code=400,
                detail=f"Pipeline already has the maximum of {max_edges} edges",
            )

        endpoint_ids = {payload.from_node_id, payload.to_node_id}
        found = await session.execute(
            select(Node.id).where(
                Node.id.in_(endpoint_ids),
                Node.pipeline_id == pipeline_id,
            )
        )
        missing = endpoint_ids - set(found.scalars().all())
        if missing:
            raise HTTPException(
                status_code=404,
                detail=(
                    "Node(s) not found in this pipeline: "
                    + ", ".join(str(n) for n in missing)
                ),
            )

        print(
            f"Adding edge {payload.from_node_id} -> {payload.to_node_id}"
        )
        if payload.from_node_id == payload.to_node_id:
            raise HTTPException(
                status_code=409,
                detail="Adding this edge would create a cycle",
            )
        downstream = await _get_downstream_nodes(session, pipeline_id, payload.to_node_id)
        if payload.from_node_id in downstream:
            raise HTTPException(
                status_code=409,
                detail="Adding this edge would create a cycle",
            )
        edge = Edge(
            pipeline_id=pipeline_id,
            from_node_id=payload.from_node_id,
            to_node_id=payload.to_node_id,
        )
        session.add(edge)

        await session.commit()
        await session.refresh(edge)
        return edge


@router.get("/{pipeline_id}/edges", response_model=list[EdgeResponse])
async def list_edges(pipeline_id: uuid.UUID):
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(Edge).where(Edge.pipeline_id == pipeline_id)
        )
        return list(result.scalars().all())


@router.delete("/{pipeline_id}/edges/{edge_id}", status_code=204)
async def delete_edge(pipeline_id: uuid.UUID, edge_id: uuid.UUID):
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(Edge).where(
                Edge.id == edge_id, Edge.pipeline_id == pipeline_id
            )
        )
        edge = result.scalar_one_or_none()
        if not edge:
            raise HTTPException(status_code=404, detail="Edge not found")
        await session.delete(edge)
        await session.commit()


@router.post(
    "/{pipeline_id}/nodes/{node_id}/compute",
    status_code=201,
    response_model=NodeResultResponse,
)
async def compute_node(pipeline_id: uuid.UUID, node_id: uuid.UUID):
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(Node).where(
                Node.id == node_id, Node.pipeline_id == pipeline_id
            )
        )
        node = result.scalar_one_or_none()
        if not node:
            raise HTTPException(status_code=404, detail="Node not found")

        node_result = NodeResult(
            node_id=node_id,
            pipeline_id=pipeline_id,
            result_data={"output": node.name, "params": node.config},
            input_hash=node.effective_hash,
            computed_at=datetime.now(timezone.utc),
        )
        session.add(node_result)
        await session.commit()
        await session.refresh(node_result)
        print(f"Computed result for node {node.name}")
        return node_result


@router.get(
    "/{pipeline_id}/results", response_model=list[NodeResultResponse]
)
async def list_results(pipeline_id: uuid.UUID):
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(NodeResult).where(NodeResult.pipeline_id == pipeline_id)
        )
        results = list(result.scalars().all())

        node_ids = {r.node_id for r in results}
        nodes_result = await session.execute(
            select(Node).where(Node.id.in_(node_ids))
        )
        effective_by_id = {
            node.id: node.effective_hash for node in nodes_result.scalars().all()
        }


        return [
            NodeResultResponse.model_validate(node).model_copy(
                update={
                    "is_stale": node.input_hash != effective_by_id.get(node.node_id)
                }
            )
            for node in results
        ]
