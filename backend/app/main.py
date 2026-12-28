# BuildKit cache verification: no runtime behavior change.
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.database import async_session_factory, init_db
from app.models.settings import AppSetting
from app.routers import api_router
from app.routers.settings import AI_MODEL_SETTING_KEY


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    async with async_session_factory() as session:
        saved_model = await session.get(AppSetting, AI_MODEL_SETTING_KEY)
        if saved_model is not None:
            settings.ai_model = saved_model.value
    yield


app = FastAPI(title=settings.app_name, lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)
# Kubernetes routes /api/* directly to the backend, while local Vite/nginx
# strips that prefix. Supporting both keeps the API consistent in both paths.
app.include_router(api_router, prefix="/api")


@app.get("/")
async def root():
    return {"app": settings.app_name, "status": "ok"}

