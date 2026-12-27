from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_session
from app.models.settings import AppSetting

router = APIRouter(prefix="/settings", tags=["settings"])

AI_MODEL_SETTING_KEY = "ai_model"


class AISettingsUpdate(BaseModel):
    model: str = Field(min_length=1, max_length=200)

    @field_validator("model")
    @classmethod
    def strip_model(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Model is required")
        return value


@router.get("/ai")
async def get_ai_settings():
    return {"model": settings.ai_model}


@router.put("/ai")
async def update_ai_settings(
    payload: AISettingsUpdate,
    session: AsyncSession = Depends(get_session),
):
    saved = await session.get(AppSetting, AI_MODEL_SETTING_KEY)
    if saved is None:
        saved = AppSetting(key=AI_MODEL_SETTING_KEY, value=payload.model)
        session.add(saved)
    else:
        saved.value = payload.model

    await session.commit()
    # Apply immediately only after persistence succeeds; main.py also reloads
    # this value after a restart.
    settings.ai_model = payload.model
    return {"model": settings.ai_model}
