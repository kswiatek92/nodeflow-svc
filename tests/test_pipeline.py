import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_create_pipeline(client: AsyncClient):
    # when
    response = await client.post("/pipelines", json={"name": "pricing_v1"})

    # then
    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "pricing_v1"
    assert "id" in body
    assert "created_at" in body


@pytest.mark.asyncio
async def test_add_nodes_to_pipeline(client: AsyncClient, pipeline: dict):
    # given
    pid = pipeline["id"]

    # when
    resp_input = await client.post(
        f"/pipelines/{pid}/nodes",
        json={
            "name": "raw_data",
            "node_type": "input",
            "config": {"source": "s3://bucket/raw"},
        },
    )
    resp_transform = await client.post(
        f"/pipelines/{pid}/nodes",
        json={
            "name": "normalize",
            "node_type": "transform",
            "config": {"operation": "z-score"},
        },
    )

    # then
    assert resp_input.status_code == 201
    assert resp_transform.status_code == 201

    input_node = resp_input.json()
    assert input_node["name"] == "raw_data"
    assert input_node["config_hash"] != ""
    assert input_node["effective_hash"] != ""

    transform_node = resp_transform.json()
    assert transform_node["pipeline_id"] == pid
    assert transform_node["node_type"] == "transform"


@pytest.mark.asyncio
async def test_add_edges_between_nodes(
    client: AsyncClient, pipeline_with_chain: dict
):
    # given
    pid = pipeline_with_chain["id"]

    # when
    resp = await client.get(f"/pipelines/{pid}/edges")

    # then
    assert resp.status_code == 200
    edges = resp.json()
    assert len(edges) == 2

    from_ids = {e["from_node_id"] for e in edges}
    to_ids = {e["to_node_id"] for e in edges}
    nodes = pipeline_with_chain["nodes"]

    assert nodes["A"]["id"] in from_ids
    assert nodes["B"]["id"] in from_ids
    assert nodes["B"]["id"] in to_ids
    assert nodes["C"]["id"] in to_ids


@pytest.mark.asyncio
async def test_list_pipeline_nodes_returns_all(
    client: AsyncClient, pipeline_with_chain: dict
):
    # given
    pid = pipeline_with_chain["id"]

    # when
    resp = await client.get(f"/pipelines/{pid}/nodes")

    # then
    assert resp.status_code == 200
    nodes = resp.json()
    assert len(nodes) == 3
    names = {n["name"] for n in nodes}
    assert names == {"A", "B", "C"}
