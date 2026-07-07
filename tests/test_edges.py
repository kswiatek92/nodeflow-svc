import uuid

import pytest
from httpx import AsyncClient

from app.routers.pipeline import _get_downstream_nodes
from app.database import AsyncSessionLocal


@pytest.mark.asyncio
async def test_get_unknown_pipeline_returns_404(client: AsyncClient):
    # when
    response = await client.get(f"/pipelines/{uuid.uuid4()}")

    # then
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_add_edge_creating_cycle_is_rejected(
    client: AsyncClient, pipeline_with_chain: dict
):
    """A -> B -> C already exists.  Adding C -> A must be rejected."""
    # given
    pid = pipeline_with_chain["id"]
    nodes = pipeline_with_chain["nodes"]

    # when
    response = await client.post(
        f"/pipelines/{pid}/edges",
        json={
            "from_node_id": nodes["C"]["id"],
            "to_node_id": nodes["A"]["id"],
        },
    )

    # then
    assert response.status_code == 409


@pytest.mark.asyncio
async def test_add_self_loop_edge_is_rejected(
    client: AsyncClient, pipeline_with_chain: dict
):
    """An edge from a node to itself is a trivial cycle and must be rejected."""
    # given
    pid = pipeline_with_chain["id"]
    node_a = pipeline_with_chain["nodes"]["A"]

    # when
    response = await client.post(
        f"/pipelines/{pid}/edges",
        json={"from_node_id": node_a["id"], "to_node_id": node_a["id"]},
    )

    # then
    assert response.status_code == 409


@pytest.mark.asyncio
async def test_add_edge_to_unknown_node_is_rejected(
    client: AsyncClient, pipeline_with_chain: dict
):
    """An edge referencing a node that does not exist must be rejected."""
    # given
    pid = pipeline_with_chain["id"]
    node_a = pipeline_with_chain["nodes"]["A"]

    # when — to_node_id points at a nonexistent node
    response = await client.post(
        f"/pipelines/{pid}/edges",
        json={
            "from_node_id": node_a["id"],
            "to_node_id": str(uuid.uuid4()),
        },
    )

    # then
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_add_edge_to_node_in_other_pipeline_is_rejected(
    client: AsyncClient, pipeline_with_chain: dict
):
    """An edge whose endpoint belongs to a different pipeline must be rejected."""
    # given — a second pipeline with its own node
    pid = pipeline_with_chain["id"]
    node_a = pipeline_with_chain["nodes"]["A"]

    other = await client.post("/pipelines", json={"name": "other"})
    other_pid = other.json()["id"]
    foreign = await client.post(
        f"/pipelines/{other_pid}/nodes",
        json={"name": "X", "node_type": "input", "config": {"k": "v"}},
    )
    foreign_id = foreign.json()["id"]

    # when — reference the foreign node from the first pipeline
    response = await client.post(
        f"/pipelines/{pid}/edges",
        json={"from_node_id": node_a["id"], "to_node_id": foreign_id},
    )

    # then
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_downstream_traversal_handles_diamond_without_duplicates(
    pipeline_with_diamond: dict,
):
    """
    Diamond:  A -> B -> D, A -> C -> D
    Downstream of A should list B, C, D — each exactly once.
    """
    # given
    pid = pipeline_with_diamond["id"]
    node_a_id = uuid.UUID(pipeline_with_diamond["nodes"]["A"]["id"])

    # when
    async with AsyncSessionLocal() as session:
        downstream = await _get_downstream_nodes(session, pid, node_a_id)

    # then
    assert len(downstream) == len(set(downstream)), (
        f"Duplicate node IDs in downstream: {downstream}"
    )
    assert len(set(downstream)) == 3
