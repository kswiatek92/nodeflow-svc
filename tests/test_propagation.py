import pytest
from httpx import AsyncClient


# @pytest.mark.skip(reason="Feature not implemented — acceptance criterion")
@pytest.mark.asyncio
async def test_update_config_recomputes_effective_hash(
    client: AsyncClient, pipeline_with_chain: dict
):
    """
    When a node's config is updated via PATCH, its effective_hash must be
    recomputed.  For a root node (no upstream), effective_hash should equal
    the hash of its own config.  For a non-root node, effective_hash must
    incorporate the upstream nodes' effective hashes.
    """
    # given
    pid = pipeline_with_chain["id"]
    node_b = pipeline_with_chain["nodes"]["B"]
    old_effective = node_b["effective_hash"]

    # when
    resp = await client.patch(
        f"/pipelines/{pid}/nodes/{node_b['id']}",
        json={"config": {"operation": "divide", "factor": 2.0}},
    )

    # then
    assert resp.status_code == 200
    updated = resp.json()
    assert updated["effective_hash"] != old_effective
    assert updated["effective_hash"] != updated["config_hash"], (
        "effective_hash should include upstream hashes, not just own config"
    )


# @pytest.mark.skip(reason="Feature not implemented — acceptance criterion")
@pytest.mark.asyncio
async def test_effective_hash_changes_when_upstream_config_changes(
    client: AsyncClient, pipeline_with_chain: dict
):
    """
    A -> B -> C.  Changing A's config must change B's effective_hash
    (because B's effective_hash depends on A's effective_hash).
    """
    # given
    pid = pipeline_with_chain["id"]
    nodes = pipeline_with_chain["nodes"]
    old_b_effective = nodes["B"]["effective_hash"]

    # when — update A's config
    await client.patch(
        f"/pipelines/{pid}/nodes/{nodes['A']['id']}",
        json={"config": {"source": "completely_different_dataset"}},
    )

    # then — B's effective_hash must have changed
    resp = await client.get(
        f"/pipelines/{pid}/nodes/{nodes['B']['id']}"
    )
    assert resp.status_code == 200
    assert resp.json()["effective_hash"] != old_b_effective
