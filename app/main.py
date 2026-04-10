from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.v1.routes import router
from app.api.v1.ws import ws_router
from app.core.config import settings
from app.core.database import close_db, init_db
from app.core.pgvector_db import close_pgvector_db, init_pgvector_db


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    await init_pgvector_db()
    yield
    await close_db()
    await close_pgvector_db()


app = FastAPI(
    title=settings.app_name,
    debug=settings.debug,
    lifespan=lifespan,
)

app.include_router(router, prefix="/api/v1")
app.include_router(ws_router)  # WebSocket 不加 prefix，路径为 /ws/code/{bank_id}


@app.get("/")
def root():
    return {"app": settings.app_name, "env": settings.app_env}
