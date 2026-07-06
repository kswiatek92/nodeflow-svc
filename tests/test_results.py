import pytest
from httpx import AsyncClient


@pytest.mark.skip(reason="Feature not implemented — acceptance criterion")
@pytest.mark.asyncio
async def test_result_becomes_stale_when_own_config_changes(
    client: AsyncClient, pipeline_with_chain: dict
):
    """
    Compute a result for node A.  Then change A's config via PATCH.
    The stored result should now be marked as stale because its
    input_hash no longer matches A's current effective_hash.
    """
    # given
    pid = pipeline_with_chain["id"]
    node_a = pipeline_with_chain["nodes"]["A"]

    resp = await client.post(
        f"/pipelines/{pid}/nodes/{node_a['id']}/compute"
    )
    assert resp.status_code == 201

    # when — update A's config
    await client.patch(
        f"/pipelines/{pid}/nodes/{node_a['id']}",
        json={"config": {"source": "completely_different_dataset"}},
    )

    # then — result should be stale
    resp = await client.get(f"/pipelines/{pid}/results")
    assert resp.status_code == 200
    results = resp.json()
    assert len(results) == 1

    result = results[0]
    assert result["node_id"] == node_a["id"]
    assert result["is_stale"] is True


@pytest.mark.skip(reason="Feature not implemented — acceptance criterion")
@pytest.mark.asyncio
async def test_result_becomes_stale_when_upstream_changes(
    client: AsyncClient, pipeline_with_chain: dict
):
    """
    A -> B -> C.  Compute a result for C.  Then change A's config.
    C's result should become stale because A's config change propagates
    through the effective hashes: A's effective_hash changes, which
    changes B's effective_hash, which changes C's effective_hash,
    making C's stored input_hash outdated.
    """
    # given
    pid = pipeline_with_chain["id"]
    nodes = pipeline_with_chain["nodes"]

    resp = await client.post(
        f"/pipelines/{pid}/nodes/{nodes['C']['id']}/compute"
    )
    assert resp.status_code == 201

    # when — update A's config (upstream of C)
    await client.patch(
        f"/pipelines/{pid}/nodes/{nodes['A']['id']}",
        json={"config": {"source": "new_upstream_source"}},
    )

    # then — C's result should be stale
    resp = await client.get(f"/pipelines/{pid}/results")
    assert resp.status_code == 200
    results = resp.json()
    assert len(results) == 1

    result = results[0]
    assert result["node_id"] == nodes["C"]["id"]
    assert result["is_stale"] is True
