import os
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI

from app.database import engine
from app.models import Base
from app.routers.pipeline import router


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield


app = FastAPI(
    title=os.getenv("APP_TITLE", "Node Flow Service"),
    debug=os.getenv("DEBUG", "false").lower() == "true",
    lifespan=lifespan,
)

app.include_router(router)


if __name__ == "__main__":
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
