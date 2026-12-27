from datetime import date, timedelta

import pytest
from httpx import AsyncClient

from app.config import settings
from app.models.settings import AppSetting
from app.services.ai_service import normalize_start_date


@pytest.mark.asyncio
async def test_ai_model_setting_is_validated_and_persisted(client: AsyncClient, session):
    original_model = settings.ai_model
    try:
        response = await client.get("/settings/ai")
        assert response.status_code == 200
        assert response.json() == {"model": original_model}

        assert (await client.put("/settings/ai", json={"model": "   "})).status_code == 422

        response = await client.put("/settings/ai", json={"model": "  qwen/qwen4-max  "})
        assert response.status_code == 200
        assert response.json() == {"model": "qwen/qwen4-max"}
        assert settings.ai_model == "qwen/qwen4-max"
        saved = await session.get(AppSetting, "ai_model")
        assert saved is not None
        assert saved.value == "qwen/qwen4-max"
    finally:
        settings.ai_model = original_model


@pytest.mark.asyncio
async def test_finalize_restart_mode_and_dates_are_authoritative(client: AsyncClient, monkeypatch):
    async def fake_finalize(message, context, history):
        return {
            "goal": {"title": "Fresh goal", "duration_weeks": 2},
            "replace_mode": "future_only",
            "plan": [{"week_number": 1, "day_of_week": 0, "activity": "Week 1", "exercises": []}],
        }

    monkeypatch.setattr("app.routers.coach.coach_finalize", fake_finalize)
    goal_id = (await client.post("/goals/", json={"title": "Old goal"})).json()["id"]

    response = await client.post("/coach/finalize", json={
        "goal_id": goal_id,
        "message": "Start fresh",
        "history": [],
        "replace_mode": "future_only",
        "restart": True,
    })

    assert response.status_code == 200
    body = response.json()
    expected_start = normalize_start_date(date.today())
    assert body["goal"]["start_date"] == expected_start.isoformat()
    assert body["goal"]["target_date"] == (
        expected_start + timedelta(weeks=2) - timedelta(days=1)
    ).isoformat()
    assert body["summary"]["weeks"] == 2

    goal = (await client.get(f"/goals/{goal_id}")).json()
    assert goal["ai_response"]["replace_mode"] == "full"
    plan = (await client.get(f"/goals/{goal_id}/plans/")).json()
    assert {entry["week_number"] for entry in plan} == {1, 2}


@pytest.mark.asyncio
async def test_finalize_normal_mode_overrides_ai_full_replace(client: AsyncClient, monkeypatch):
    async def fake_finalize(message, context, history):
        return {
            "goal": {"title": "Updated goal", "duration_weeks": 1},
            "replace_mode": "full",
            "plan": [{"week_number": 1, "day_of_week": 0, "activity": "New", "exercises": []}],
        }

    monkeypatch.setattr("app.routers.coach.coach_finalize", fake_finalize)
    goal_id = (await client.post("/goals/", json={
        "title": "Goal", "start_date": "2000-01-02",
    })).json()["id"]
    past = (await client.post(f"/goals/{goal_id}/plans/", json={
        "goal_id": goal_id,
        "week_number": 1,
        "day_of_week": 0,
        "activity": "Past",
    })).json()

    response = await client.post("/coach/finalize", json={
        "goal_id": goal_id,
        "message": "Update future only",
        "history": [],
        "replace_mode": "future_only",
    })

    assert response.status_code == 200
    goal = (await client.get(f"/goals/{goal_id}")).json()
    assert goal["ai_response"]["replace_mode"] == "future_only"
    preserved = await client.get(f"/goals/{goal_id}/plans/{past['id']}")
    assert preserved.status_code == 200
    assert preserved.json()["activity"] == "Past"
