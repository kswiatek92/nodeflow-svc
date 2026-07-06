import os

os.environ["DATABASE_URL"] = (
    "postgresql+asyncpg://nodeflow:nodeflow@localhost:5432/nodeflow_test"
)

from collections.abc import AsyncGenerator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import event, text

from app.database import engine
from app.main import app
from app.models import Base


@pytest_asyncio.fixture(scope="session", autouse=True)
async def setup_database():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


@pytest_asyncio.fixture(autouse=True)
async def clean_tables():
    yield
    async with engine.begin() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            await conn.execute(text(f"TRUNCATE {table.name} CASCADE"))


@pytest_asyncio.fixture
async def client() -> AsyncGenerator[AsyncClient, None]:
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as c:
        yield c


@pytest.fixture
def query_log():
    queries: list[str] = []

    def _listener(conn, cursor, statement, parameters, context, executemany):
        if statement.strip().upper().startswith("SELECT"):
            queries.append(statement)

    event.listen(engine.sync_engine, "before_cursor_execute", _listener)
    yield queries
    event.remove(engine.sync_engine, "before_cursor_execute", _listener)


async def _create_node(client, pipeline_id, name, node_type, config):
    resp = await client.post(
        f"/pipelines/{pipeline_id}/nodes",
        json={"name": name, "node_type": node_type, "config": config},
    )
    assert resp.status_code == 201
    return resp.json()


async def _create_edge(client, pipeline_id, from_id, to_id):
    resp = await client.post(
        f"/pipelines/{pipeline_id}/edges",
        json={"from_node_id": from_id, "to_node_id": to_id},
    )
    assert resp.status_code == 201
    return resp.json()


@pytest_asyncio.fixture
async def pipeline(client: AsyncClient) -> dict:
    resp = await client.post("/pipelines", json={"name": "test_pipeline"})
    assert resp.status_code == 201
    return resp.json()


@pytest_asyncio.fixture
async def pipeline_with_chain(client: AsyncClient, pipeline: dict) -> dict:
    """Build A -> B -> C linear chain."""
    pid = pipeline["id"]

    node_a = await _create_node(
        client, pid, "A", "input", {"source": "dataset_a"}
    )
    node_b = await _create_node(
        client, pid, "B", "transform", {"operation": "multiply", "factor": 1.1}
    )
    node_c = await _create_node(
        client, pid, "C", "output", {"format": "csv", "destination": "/out"}
    )

    await _create_edge(client, pid, node_a["id"], node_b["id"])
    await _create_edge(client, pid, node_b["id"], node_c["id"])

    return {
        **pipeline,
        "nodes": {"A": node_a, "B": node_b, "C": node_c},
    }


@pytest_asyncio.fixture
async def pipeline_with_diamond(client: AsyncClient, pipeline: dict) -> dict:
    """
    Build diamond DAG:
        A
       / \\
      B   C
       \\ /
        D
    """
    pid = pipeline["id"]

    node_a = await _create_node(
        client, pid, "A", "input", {"source": "raw_data"}
    )
    node_b = await _create_node(
        client, pid, "B", "transform", {"operation": "filter", "threshold": 10}
    )
    node_c = await _create_node(
        client, pid, "C", "transform", {"operation": "normalize", "method": "z-score"}
    )
    node_d = await _create_node(
        client, pid, "D", "output", {"format": "parquet", "destination": "/merged"}
    )

    await _create_edge(client, pid, node_a["id"], node_b["id"])
    await _create_edge(client, pid, node_a["id"], node_c["id"])
    await _create_edge(client, pid, node_b["id"], node_d["id"])
    await _create_edge(client, pid, node_c["id"], node_d["id"])

    return {
        **pipeline,
        "nodes": {"A": node_a, "B": node_b, "C": node_c, "D": node_d},
    }
