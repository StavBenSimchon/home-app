import uuid

import pytest
from httpx import AsyncClient


async def _mk_goal_with_session(client: AsyncClient) -> tuple[str, str, str, str]:
    """Create goal → plan entry → exercise → session. Returns ids."""
    goal_id = (await client.post("/goals/", json={"title": "Fat loss"})).json()["id"]
    entry_id = (await client.post(f"/goals/{goal_id}/plans/", json={
        "goal_id": goal_id, "week_number": 1, "day_of_week": 0, "activity": "Workout A — Upper",
    })).json()["id"]
    ex_id = (await client.post(f"/goals/{goal_id}/plans/{entry_id}/exercises/", json={
        "plan_entry_id": entry_id, "name": "Bench Press", "sets": 3, "reps": 8, "reps_max": 10,
        "weight": 80, "rir_target": 2,
    })).json()["id"]
    session_id = (await client.post(
        f"/goals/{goal_id}/sessions/entries/{entry_id}", json={}
    )).json()["id"]
    return goal_id, entry_id, ex_id, session_id


@pytest.mark.asyncio
async def test_exercise_rep_range_fields(client: AsyncClient):
    goal_id, entry_id, ex_id, _ = await _mk_goal_with_session(client)
    resp = await client.get(f"/goals/{goal_id}/plans/{entry_id}/exercises/")
    assert resp.status_code == 200
    exercises = resp.json()
    assert exercises[0]["reps_max"] == 10
    assert exercises[0]["rir_target"] == 2


@pytest.mark.asyncio
async def test_log_sets_and_previous(client: AsyncClient):
    goal_id, entry_id, ex_id, session_id = await _mk_goal_with_session(client)

    resp = await client.post(f"/goals/{goal_id}/sessions/{session_id}/sets", json={"sets": [
        {"exercise_id": ex_id, "set_number": 1, "weight": 80, "reps": 10, "rir": 2},
        {"exercise_id": ex_id, "set_number": 2, "weight": 80, "reps": 9, "rir": 1},
    ]})
    assert resp.status_code == 200
    logs = resp.json()["set_logs"]
    assert len(logs) == 2
    assert logs[0]["reps"] == 10

    # Autosave is still a draft; finishing promotes it into immutable history.
    await client.post(
        f"/goals/{goal_id}/sessions/{session_id}/exercises/{ex_id}/finish",
        json={"sets": resp.json()["set_logs"]},
    )

    # previous performance endpoint
    prev = await client.get(
        f"/goals/{goal_id}/sessions/entries/{entry_id}/previous?exercise_id={ex_id}")
    assert prev.status_code == 200
    assert prev.json()["sets"][0]["weight"] == 80


@pytest.mark.asyncio
async def test_log_set_upsert(client: AsyncClient):
    goal_id, entry_id, ex_id, session_id = await _mk_goal_with_session(client)
    await client.post(f"/goals/{goal_id}/sessions/{session_id}/sets", json={"sets": [
        {"exercise_id": ex_id, "set_number": 1, "weight": 80, "reps": 10, "rir": 2},
    ]})
    await client.post(f"/goals/{goal_id}/sessions/{session_id}/sets", json={"sets": [
        {"exercise_id": ex_id, "set_number": 1, "weight": 82.5, "reps": 9, "rir": 1},
    ]})
    resp = await client.post(f"/goals/{goal_id}/sessions/{session_id}/sets", json={"sets": []})
    resp = await client.post(f"/goals/{goal_id}/sessions/{session_id}/sets", json={"sets": []})
    assert len(resp.json()["set_logs"]) == 1
    assert resp.json()["set_logs"][0]["weight"] == 82.5


@pytest.mark.asyncio
async def test_complete_session_marks_entry(client: AsyncClient):
    goal_id, entry_id, ex_id, session_id = await _mk_goal_with_session(client)
    resp = await client.post(f"/goals/{goal_id}/sessions/{session_id}/complete")
    assert resp.status_code == 200
    assert resp.json()["status"] == "completed"
    entry = await client.get(f"/goals/{goal_id}/plans/{entry_id}")
    assert entry.json()["completed"] is True


@pytest.mark.asyncio
async def test_progress_endpoint(client: AsyncClient):
    goal_id, entry_id, ex_id, session_id = await _mk_goal_with_session(client)
    await client.post(f"/goals/{goal_id}/sessions/{session_id}/exercises/{ex_id}/finish", json={"sets": [
        {"exercise_id": ex_id, "set_number": 1, "weight": 80, "reps": 10, "rir": 2},
    ]})
    resp = await client.get(f"/goals/{goal_id}/progress/")
    assert resp.status_code == 200
    data = resp.json()
    assert data["consistency"]["planned"] == 1
    names = [t["exercise_name"] for t in data["trends"]]
    assert "Bench Press" in names


@pytest.mark.asyncio
async def test_insights_generate_list_dismiss(client: AsyncClient):
    goal_id, _, _, _ = await _mk_goal_with_session(client)
    # add weight so an insight can form
    await client.post("/weight/", json={"weight_kg": 80})
    await client.post("/weight/", json={"weight_kg": 79})
    gen = await client.post(f"/goals/{goal_id}/insights/generate")
    assert gen.status_code == 200

    listed = await client.get(f"/goals/{goal_id}/insights/?status=open")
    assert listed.status_code == 200
    if listed.json():
        ins_id = listed.json()[0]["id"]
        dismiss = await client.post(f"/goals/{goal_id}/insights/{ins_id}/dismiss")
        assert dismiss.status_code == 200
        assert dismiss.json()["status"] == "dismissed"


@pytest.mark.asyncio
async def test_insights_have_no_actions(client: AsyncClient):
    """Insights are informational only — program changes go through coach finalize."""
    goal_id, _, _, _ = await _mk_goal_with_session(client)
    await client.post("/weight/", json={"weight_kg": 80})
    await client.post("/weight/", json={"weight_kg": 79})
    await client.post(f"/goals/{goal_id}/insights/generate")
    listed = await client.get(f"/goals/{goal_id}/insights/?status=open")
    assert listed.status_code == 200
    for ins in listed.json():
        assert ins.get("action") is None


@pytest.mark.asyncio
async def test_coach_actions_endpoint_is_gone(client: AsyncClient):
    goal_id = (await client.post("/goals/", json={"title": "G"})).json()["id"]
    resp = await client.post("/coach/actions", json={"goal_id": goal_id, "action": {"type": "whatever"}})
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_open_session_is_idempotent_per_day(client: AsyncClient):
    goal_id, entry_id, _, session_id = await _mk_goal_with_session(client)
    again = await client.post(f"/goals/{goal_id}/sessions/entries/{entry_id}", json={})
    assert again.status_code in (200, 201)
    assert again.json()["id"] == session_id


@pytest.mark.asyncio
async def test_finish_exercise_logs_sets_and_marks_done(client: AsyncClient):
    goal_id, entry_id, ex_id, session_id = await _mk_goal_with_session(client)
    resp = await client.post(
        f"/goals/{goal_id}/sessions/{session_id}/exercises/{ex_id}/finish",
        json={"sets": [
            {"exercise_id": ex_id, "set_number": 1, "weight": 80, "reps": 10, "rir": 2},
            {"exercise_id": ex_id, "set_number": 2, "weight": 80, "reps": 8, "rir": 0},
        ]},
    )
    assert resp.status_code == 200
    assert len(resp.json()["set_logs"]) == 2

    exercises = (await client.get(f"/goals/{goal_id}/plans/{entry_id}/exercises/")).json()
    assert exercises[0]["completed"] is True


@pytest.mark.asyncio
async def test_finished_exercise_cannot_be_removed_from_calendar(client: AsyncClient):
    goal_id, entry_id, ex_id, session_id = await _mk_goal_with_session(client)
    await client.post(
        f"/goals/{goal_id}/sessions/{session_id}/exercises/{ex_id}/finish",
        json={"sets": [{"exercise_id": ex_id, "set_number": 1, "weight": 80, "reps": 10, "rir": 2}]},
    )
    resp = await client.post(f"/goals/{goal_id}/sessions/{session_id}/exercises/{ex_id}/unfinish")
    assert resp.status_code == 409

    exercises = (await client.get(f"/goals/{goal_id}/plans/{entry_id}/exercises/")).json()
    assert exercises[0]["completed"] is True
    history = await client.get(f"/goals/{goal_id}/sessions/log")
    assert len(history.json()) == 1


@pytest.mark.asyncio
async def test_exercise_log_feed(client: AsyncClient):
    goal_id, _, ex_id, session_id = await _mk_goal_with_session(client)
    await client.post(
        f"/goals/{goal_id}/sessions/{session_id}/exercises/{ex_id}/finish",
        json={"sets": [
            {"exercise_id": ex_id, "set_number": 1, "weight": 80, "reps": 10, "rir": 2},
            {"exercise_id": ex_id, "set_number": 2, "weight": 82.5, "reps": 6, "rir": 0},
        ]},
    )
    resp = await client.get(f"/goals/{goal_id}/sessions/log")
    assert resp.status_code == 200
    items = resp.json()
    assert len(items) == 1
    item = items[0]
    assert item["exercise_name"] == "Bench Press"
    assert item["top_weight"] == 82.5
    assert item["total_reps"] == 16
    assert item["failure_sets"] == [2]
    assert item["sets"][1]["failure"] is True


@pytest.mark.asyncio
async def test_finished_history_survives_plan_and_exercise_deletion(client: AsyncClient):
    goal_id, entry_id, ex_id, session_id = await _mk_goal_with_session(client)
    await client.post(
        f"/goals/{goal_id}/sessions/{session_id}/exercises/{ex_id}/finish",
        json={"sets": [{"exercise_id": ex_id, "set_number": 1, "weight": 80, "reps": 10, "rir": 1}]},
    )

    # This removes the mutable plan exercise via cascade, but not its snapshot history.
    assert (await client.delete(f"/goals/{goal_id}/plans/{entry_id}")).status_code == 204
    history = await client.get(f"/goals/{goal_id}/sessions/log")
    assert history.status_code == 200
    assert len(history.json()) == 1
    assert history.json()[0]["exercise_name"] == "Bench Press"
    assert history.json()[0]["source_exercise_id"] is None
    assert history.json()[0]["sets"][0]["weight"] == 80


@pytest.mark.asyncio
async def test_workout_tab_can_edit_set_count_values_and_date_then_delete(client: AsyncClient):
    goal_id, _, ex_id, session_id = await _mk_goal_with_session(client)
    await client.post(
        f"/goals/{goal_id}/sessions/{session_id}/exercises/{ex_id}/finish",
        json={"sets": [{"exercise_id": ex_id, "set_number": 1, "weight": 80, "reps": 10, "rir": 1}]},
    )
    item = (await client.get(f"/goals/{goal_id}/sessions/log")).json()[0]

    updated = await client.patch(f"/goals/{goal_id}/sessions/log/{item['id']}", json={
        "performed_at": "2026-08-20",
        "exercise_name": "Edited Bench Press",
        "sets": [
            {"set_number": 1, "weight": 82.5, "reps": 9, "rir": 1},
            {"set_number": 2, "weight": 82.5, "reps": 8, "rir": 0},
            {"set_number": 3, "weight": 80, "reps": 10, "rir": 2},
        ],
    })
    assert updated.status_code == 200
    body = updated.json()
    assert body["performed_at"] == "2026-08-20"
    assert body["exercise_name"] == "Edited Bench Press"
    assert len(body["sets"]) == 3
    assert body["top_weight"] == 82.5
    assert body["total_reps"] == 27
    assert body["failure_sets"] == [2]

    deleted = await client.delete(f"/goals/{goal_id}/sessions/log/{item['id']}")
    assert deleted.status_code == 204
    assert (await client.get(f"/goals/{goal_id}/sessions/log")).json() == []


@pytest.mark.asyncio
async def test_finish_rejects_foreign_exercise(client: AsyncClient):
    goal_id, _, _, session_id = await _mk_goal_with_session(client)
    other_entry = (await client.post(f"/goals/{goal_id}/plans/", json={
        "goal_id": goal_id, "week_number": 1, "day_of_week": 3, "activity": "Other",
    })).json()
    other_ex = (await client.post(f"/goals/{goal_id}/plans/{other_entry['id']}/exercises/", json={
        "plan_entry_id": other_entry["id"], "name": "Squat", "sets": 3,
    })).json()
    resp = await client.post(
        f"/goals/{goal_id}/sessions/{session_id}/exercises/{other_ex['id']}/finish",
        json={"sets": [{"exercise_id": other_ex["id"], "set_number": 1, "weight": 100, "reps": 5, "rir": 1}]},
    )
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_finish_exercise_is_idempotent_even_if_duplicate_logs_exist(client: AsyncClient, session):
    """Multiple autosaves or race conditions must never crash with MultipleResultsFound."""
    import uuid as _uuid
    from datetime import date
    from app.models.session import WorkoutExerciseLog

    goal_id, _, ex_id, session_id = await _mk_goal_with_session(client)
    log1 = WorkoutExerciseLog(
        session_id=_uuid.UUID(session_id), source_exercise_id=_uuid.UUID(ex_id),
        exercise_name="Bench Press", performed_at=date.today(),
    )
    log2 = WorkoutExerciseLog(
        session_id=_uuid.UUID(session_id), source_exercise_id=_uuid.UUID(ex_id),
        exercise_name="Bench Press", performed_at=date.today(),
    )
    session.add(log1)
    session.add(log2)
    await session.commit()

    resp = await client.post(
        f"/goals/{goal_id}/sessions/{session_id}/exercises/{ex_id}/finish",
        json={"sets": [
            {"exercise_id": ex_id, "set_number": 1, "weight": 80, "reps": 10, "rir": 2},
        ]},
    )
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_finalize_preserves_logged_history_and_replaces_future_plan(client: AsyncClient, session):
    """Regression: finalizing must never cascade-delete WorkoutSession/SetLog rows."""
    import uuid as _uuid

    from app.services.ai_service import update_goal_with_plan

    goal_id, entry_id, ex_id, session_id = await _mk_goal_with_session(client)
    await client.post(
        f"/goals/{goal_id}/sessions/{session_id}/exercises/{ex_id}/finish",
        json={"sets": [
            {"exercise_id": ex_id, "set_number": 1, "weight": 80, "reps": 10, "rir": 2},
            {"exercise_id": ex_id, "set_number": 2, "weight": 80, "reps": 9, "rir": 1},
        ]},
    )
    future = (await client.post(f"/goals/{goal_id}/plans/", json={
        "goal_id": goal_id, "week_number": 2, "day_of_week": 0, "activity": "Old Future Workout",
    })).json()
    await client.post(f"/goals/{goal_id}/plans/{future['id']}/exercises/", json={
        "plan_entry_id": future["id"], "name": "Old Future Exercise", "sets": 3,
        "reps": 8, "reps_max": 10, "weight": 50, "rir_target": 2,
    })

    output = {
        "goal": {"title": "Updated Goal"},
        "replace_mode": "future_only",
        "plan": [
            {
                "week_number": 1, "day_of_week": 0, "activity": "Renamed Current Workout",
                "duration_minutes": 45,
                "exercises": [{"name": "Replacement Bench", "sets": 3, "reps": 8, "reps_max": 10}],
            },
            {
                "week_number": 2, "day_of_week": 0, "activity": "New Future Workout",
                "duration_minutes": 45,
                "exercises": [{"name": "New Future Exercise", "sets": 3, "reps": 10, "reps_max": 12}],
            },
        ],
    }
    result = await update_goal_with_plan(output, session, _uuid.UUID(goal_id), raw_json=output)
    assert result["history_preserved"] == 1  # logged entry preserved

    # Workout tab history is preserved independently of plan changes
    history = await client.get(f"/goals/{goal_id}/sessions/log")
    assert history.status_code == 200
    assert len(history.json()) == 1
    assert history.json()[0]["exercise_name"] == "Bench Press"
    assert len(history.json()[0]["sets"]) == 2

    # Unstarted future rows are replaced, not accumulated.
    assert (await client.get(f"/goals/{goal_id}/plans/{future['id']}")).status_code == 404
    plan = (await client.get(f"/goals/{goal_id}/plans/")).json()
    week2 = [entry for entry in plan if entry["week_number"] == 2]
    assert len(week2) == 1
    assert week2[0]["activity"] == "New Future Workout"
    assert week2[0]["exercises"][0]["name"] == "New Future Exercise"


@pytest.mark.asyncio
async def test_finalize_future_only_preserves_past_entries(client: AsyncClient, session):
    """future_only mode must not touch past calendar entries."""
    import uuid as _uuid
    from datetime import date, timedelta

    from app.services.ai_service import update_goal_with_plan

    goal_id = (await client.post("/goals/", json={
        "title": "Test", "start_date": (date.today() - timedelta(days=14)).isoformat(),
    })).json()["id"]
    # Week 1 is explicitly in the past; week 3 is explicitly in the future.
    past = (await client.post(f"/goals/{goal_id}/plans/", json={
        "goal_id": goal_id, "week_number": 1, "day_of_week": 0, "activity": "Past Workout",
    })).json()
    # Future entry (week 3, day 0)
    future = (await client.post(f"/goals/{goal_id}/plans/", json={
        "goal_id": goal_id, "week_number": 3, "day_of_week": 0, "activity": "Future Workout",
    })).json()

    output = {
        "goal": {"title": "Test"},
        "replace_mode": "future_only",
        "plan": [
            {"week_number": 3, "day_of_week": 0, "activity": "New Future Workout", "duration_minutes": 30, "exercises": []},
        ],
    }
    result = await update_goal_with_plan(output, session, _uuid.UUID(goal_id), raw_json=output)

    plan = (await client.get(f"/goals/{goal_id}/plans/")).json()
    activities = [e["activity"] for e in plan]
    assert "Past Workout" in activities  # past entry preserved
    assert "Future Workout" not in activities
    assert "New Future Workout" in activities  # future entry replaced
    assert result["history_preserved"] >= 1  # at least the past entry


@pytest.mark.asyncio
async def test_finalize_full_replace_changes_past_entries(client: AsyncClient, session):
    """full mode must replace unlogged past entries (start fresh)."""
    import uuid as _uuid

    from app.services.ai_service import update_goal_with_plan

    goal_id = (await client.post("/goals/", json={"title": "Test"})).json()["id"]
    # Past entry (no logs)
    past = (await client.post(f"/goals/{goal_id}/plans/", json={
        "goal_id": goal_id, "week_number": 1, "day_of_week": 0, "activity": "Old Past Workout",
    })).json()

    output = {
        "goal": {"title": "Test"},
        "replace_mode": "full",
        "plan": [
            {"week_number": 1, "day_of_week": 0, "activity": "Fresh Start Workout", "duration_minutes": 30, "exercises": []},
        ],
    }
    result = await update_goal_with_plan(output, session, _uuid.UUID(goal_id), raw_json=output)

    plan = (await client.get(f"/goals/{goal_id}/plans/")).json()
    activities = [e["activity"] for e in plan]
    assert "Old Past Workout" not in activities  # past entry replaced
    assert "Fresh Start Workout" in activities  # new entry created


@pytest.mark.asyncio
async def test_finalize_full_restart_replaces_calendar_but_preserves_workout_history(client: AsyncClient, session):
    """A fresh start replaces logged calendar rows without deleting their history."""
    import uuid as _uuid

    from app.models.session import WorkoutSession
    from app.services.ai_service import update_goal_with_plan

    goal_id, entry_id, ex_id, session_id = await _mk_goal_with_session(client)
    await client.post(
        f"/goals/{goal_id}/sessions/{session_id}/exercises/{ex_id}/finish",
        json={"sets": [{"exercise_id": ex_id, "set_number": 1, "weight": 80, "reps": 10, "rir": 2}]},
    )
    output = {
        "goal": {"title": "Fresh goal", "duration_weeks": 1},
        "replace_mode": "full",
        "plan": [
            {"week_number": 1, "day_of_week": 0, "activity": "Fresh Week 1", "exercises": []},
        ],
    }

    result = await update_goal_with_plan(output, session, _uuid.UUID(goal_id), raw_json=output)

    assert (await client.get(f"/goals/{goal_id}/plans/{entry_id}")).status_code == 404
    plan = (await client.get(f"/goals/{goal_id}/plans/")).json()
    assert [entry["activity"] for entry in plan] == ["Fresh Week 1"]
    assert result["summary"] == {"weeks": 1, "activities": 1, "exercises": 0}

    history = (await client.get(f"/goals/{goal_id}/sessions/log")).json()
    assert len(history) == 1
    assert history[0]["exercise_name"] == "Bench Press"
    assert history[0]["sets"][0]["weight"] == 80
    workout_session = await session.get(WorkoutSession, _uuid.UUID(session_id))
    await session.refresh(workout_session)
    assert workout_session.plan_entry_id is None


@pytest.mark.asyncio
async def test_plan_summary_counts_weeks_expanded_from_template(client: AsyncClient, session):
    import uuid as _uuid

    from app.services.ai_service import update_goal_with_plan

    goal_id = (await client.post("/goals/", json={"title": "Test"})).json()["id"]
    output = {
        "goal": {"title": "Test", "duration_weeks": 3},
        "replace_mode": "full",
        "plan": [{"week_number": 1, "day_of_week": 0, "activity": "Workout", "exercises": []}],
    }
    result = await update_goal_with_plan(output, session, _uuid.UUID(goal_id), raw_json=output)

    assert result["summary"]["weeks"] == 3
    assert result["summary"]["activities"] == 3


@pytest.mark.asyncio
async def test_analysis_data_crosses_windows(client: AsyncClient, session):
    """7/14-day windows must aggregate logged sets, volume, failures and adherence."""
    goal_id, entry_id, ex_id, session_id = await _mk_goal_with_session(client)
    await client.post(
        f"/goals/{goal_id}/sessions/{session_id}/exercises/{ex_id}/finish",
        json={"sets": [
            {"exercise_id": ex_id, "set_number": 1, "weight": 80, "reps": 10, "rir": 2},
            {"exercise_id": ex_id, "set_number": 2, "weight": 80, "reps": 8, "rir": 0},
        ]},
    )
    await client.post("/weight/", json={"weight_kg": 80, "fat_percentage": 20, "muscle_percentage": 40})

    import uuid as _uuid

    from app.services.insights import build_analysis_data, has_enough_data

    data = await build_analysis_data(session, _uuid.UUID(goal_id))
    w7 = data["windows"]["last_7_days"]
    assert w7["workouts_logged"] == 1
    assert w7["sets_logged"] == 2
    assert w7["total_volume_kg"] == 80 * 10 + 80 * 8
    assert w7["failure_sets"] == 1
    assert w7["avg_rir"] == 1.0
    assert w7["exercises"][0]["exercise"] == "Bench Press"
    assert w7["exercises"][0]["top_weight"] == 80
    assert data["windows"]["last_14_days"]["sets_logged"] == 2
    assert has_enough_data(data) is True


@pytest.mark.asyncio
async def test_analysis_reviews_calendar_workouts_and_progress_for_exact_windows(client: AsyncClient, session):
    from datetime import date, timedelta

    today = date.today()
    goal_id = (await client.post("/goals/", json={
        "title": "Window review", "start_date": str(today - timedelta(days=10)),
    })).json()["id"]

    async def add_entry(week: int, day: int, activity: str) -> dict:
        response = await client.post(f"/goals/{goal_id}/plans/", json={
            "goal_id": goal_id, "week_number": week, "day_of_week": day, "activity": activity,
        })
        return response.json()

    async def log_workout(entry: dict, performed_at: date, weight: float) -> None:
        exercise = (await client.post(
            f"/goals/{goal_id}/plans/{entry['id']}/exercises/",
            json={"plan_entry_id": entry["id"], "name": "Bench Press", "sets": 1, "reps": 10},
        )).json()
        workout = (await client.post(
            f"/goals/{goal_id}/sessions/entries/{entry['id']}",
            json={"performed_at": str(performed_at)},
        )).json()
        response = await client.post(
            f"/goals/{goal_id}/sessions/{workout['id']}/exercises/{exercise['id']}/finish",
            json={"sets": [{"exercise_id": exercise["id"], "set_number": 1, "weight": weight, "reps": 10, "rir": 2}]},
        )
        assert response.status_code == 200

    # The old entry is 10 days ago; the recent entry is today.
    old_entry = await add_entry(1, 6, "Old workout")
    recent_entry = await add_entry(2, 2, "Recent workout")
    await client.patch(
        f"/goals/{goal_id}/plans/{recent_entry['id']}", json={"completed": True}
    )
    await log_workout(old_entry, today - timedelta(days=8), 80)
    await log_workout(recent_entry, today, 82)
    await client.post("/weight/", json={"weight_kg": 80, "measured_at": str(today - timedelta(days=8))})
    await client.post("/weight/", json={"weight_kg": 79, "measured_at": str(today)})

    from app.services.insights import build_analysis_data
    import uuid as _uuid

    data = await build_analysis_data(session, _uuid.UUID(goal_id))
    w7 = data["windows"]["last_7_days"]
    w14 = data["windows"]["last_14_days"]

    assert w7["start_date"] == str(today - timedelta(days=6))
    assert w7["end_date"] == str(today)
    assert w7["workouts_logged"] == 1
    assert (w7["planned_activities"], w7["completed_activities"]) == (1, 1)
    assert w7["adherence_pct"] == 100
    assert w7["measurements"] == 1
    assert w7["body_change"] == {}

    assert w14["start_date"] == str(today - timedelta(days=13))
    assert w14["workouts_logged"] == 2
    assert (w14["planned_activities"], w14["completed_activities"]) == (2, 1)
    assert w14["adherence_pct"] == 50
    assert w14["body_change"]["weight_kg"] == -1
    assert w14["exercises"][0]["weight_change_kg"] == 2

    for window in (w7, w14):
        assert "Calendar:" in window["conclusion"]
        assert "Workouts:" in window["conclusion"]
        assert "Progress:" in window["conclusion"]
    assert "Bench Press 80→82 kg" in w14["conclusion"]


@pytest.mark.asyncio
async def test_analyze_endpoint_returns_payload_and_dedupes(client: AsyncClient):
    """Without an AI key the endpoint must still return a usable rule-based analysis."""
    goal_id, _, ex_id, session_id = await _mk_goal_with_session(client)
    await client.post(
        f"/goals/{goal_id}/sessions/{session_id}/exercises/{ex_id}/finish",
        json={"sets": [{"exercise_id": ex_id, "set_number": 1, "weight": 80, "reps": 10, "rir": 0}]},
    )

    resp = await client.post(f"/goals/{goal_id}/insights/analyze")
    assert resp.status_code == 200
    body = resp.json()
    assert body["kind"] == "analysis"
    payload = body["payload"]
    assert payload["assessment"]
    assert payload["recommendations"]
    assert payload["metrics"]["last_7_days"]["sets_logged"] == 1
    assert payload["metrics"]["last_14_days"]["days"] == 14

    # same day → reuse, unless forced
    again = await client.post(f"/goals/{goal_id}/insights/analyze")
    assert again.json()["id"] == body["id"]
    forced = await client.post(f"/goals/{goal_id}/insights/analyze?force=true")
    assert forced.json()["id"] != body["id"]


@pytest.mark.asyncio
async def test_progression_preview_and_apply_updates_next_week_only(client: AsyncClient):
    goal_id, entry_id, ex_id, session_id = await _mk_goal_with_session(client)
    # Current session reaches the top of the range at the target RIR.
    await client.post(
        f"/goals/{goal_id}/sessions/{session_id}/exercises/{ex_id}/finish",
        json={"sets": [
            {"exercise_id": ex_id, "set_number": 1, "weight": 80, "reps": 10, "rir": 2},
            {"exercise_id": ex_id, "set_number": 2, "weight": 80, "reps": 10, "rir": 2},
            {"exercise_id": ex_id, "set_number": 3, "weight": 80, "reps": 10, "rir": 2},
        ]},
    )
    week2 = (await client.post(f"/goals/{goal_id}/plans/", json={
        "goal_id": goal_id, "week_number": 2, "day_of_week": 0, "activity": "Workout A — Upper",
    })).json()
    week2_ex = (await client.post(f"/goals/{goal_id}/plans/{week2['id']}/exercises/", json={
        "plan_entry_id": week2["id"], "name": "Bench Press", "sets": 3,
        "reps": 8, "reps_max": 10, "weight": 80, "rir_target": 2,
    })).json()

    analysis = await client.post(f"/goals/{goal_id}/insights/analyze?force=true")
    assert analysis.status_code == 200
    targets = analysis.json()["payload"]["progression_targets"]
    assert len(targets) == 1
    assert targets[0]["exercise"] == "Bench Press"
    assert targets[0]["week_number"] == 2
    assert targets[0]["decision"] == "increase_load"
    assert targets[0]["target_weight_kg"] == 82.0

    applied = await client.post(
        f"/goals/{goal_id}/insights/{analysis.json()['id']}/apply-progression"
    )
    assert applied.status_code == 200
    assert applied.json()["updated"] == 1
    assert applied.json()["week_number"] == 2

    week2_after = await client.get(f"/goals/{goal_id}/plans/{week2['id']}/exercises/")
    changed = next(e for e in week2_after.json() if e["id"] == week2_ex["id"])
    assert changed["weight"] == 82.0
    assert changed["reps"] == 8
    assert changed["reps_max"] == 10
    assert changed["rir_target"] == 2

    # Historical/current-week prescription is untouched, and apply is idempotent.
    current = await client.get(f"/goals/{goal_id}/plans/{entry_id}/exercises/")
    assert next(e for e in current.json() if e["id"] == ex_id)["weight"] == 80
    again = await client.post(
        f"/goals/{goal_id}/insights/{analysis.json()['id']}/apply-progression"
    )
    assert again.json()["already_applied"] is True


def test_progression_load_bounds_only_block_implausible_jumps():
    from app.services.insights import _bounded_load

    assert _bounded_load(82.5, 80, "increase_load") == 82.5
    assert _bounded_load(120, 80, "increase_load") == 88.0  # max +10%
    assert _bounded_load(60, 80, "deload") == 64.0  # deload floor -20%


@pytest.mark.asyncio
async def test_analyze_with_no_data_explains_what_is_missing(client: AsyncClient):
    goal_id = (await client.post("/goals/", json={"title": "Fresh"})).json()["id"]
    resp = await client.post(f"/goals/{goal_id}/insights/analyze")
    assert resp.status_code == 200
    payload = resp.json()["payload"]
    assert resp.json()["severity"] == "info"
    assert "Calendar" in " ".join(payload["recommendations"])


def test_fallback_analysis_flags_failure_and_plateau():
    from app.services.insights import fallback_analysis

    data = {
        "windows": {
            "last_7_days": {
                "days": 7, "workouts_logged": 3, "sets_logged": 12, "total_volume_kg": 5000.0,
                "failure_sets": 5, "avg_rir": 0.5, "planned_activities": 5, "completed_activities": 2,
                "adherence_pct": 40.0, "measurements": 1, "body_change": {"weight_kg": -0.4}, "exercises": [],
            },
            "last_14_days": {
                "days": 14, "workouts_logged": 6, "sets_logged": 24, "total_volume_kg": 11000.0,
                "failure_sets": 7, "avg_rir": 1.0, "planned_activities": 10, "completed_activities": 6,
                "adherence_pct": 60.0, "measurements": 2, "body_change": {"weight_kg": -0.8}, "exercises": [],
            },
        },
        "exercise_history": [
            {"exercise": "Bench Press", "history": [
                {"date": "2026-08-10", "top_weight": 80.0},
                {"date": "2026-08-17", "top_weight": 80.0},
                {"date": "2026-08-24", "top_weight": 80.0},
            ]},
        ],
    }
    result = fallback_analysis(data)
    assert result["severity"] == "warning"
    joined = " ".join(result["observations"] + result["recommendations"])
    assert "failure" in joined.lower()
    assert "Bench Press" in joined
    assert "adherence" in joined.lower()


def test_normalize_start_date_never_in_the_past_and_is_sunday():
    from datetime import date, timedelta

    from app.services.ai_service import normalize_start_date

    today = date.today()
    sunday = today - timedelta(days=(today.weekday() + 1) % 7)

    # None → this week's Sunday
    assert normalize_start_date(None) == sunday
    # Past date (AI hallucinating last year) → this week's Sunday
    assert normalize_start_date(date(2020, 3, 5)) == sunday
    # Future date → snapped back to its own Sunday (weekday() == 6 in python)
    future = today + timedelta(days=20)
    got = normalize_start_date(future)
    assert got.weekday() == 6 and got <= future


def test_plan_summary_and_max_week():
    from app.services.ai_service import max_week, plan_summary

    plan = [
        {"week_number": 1, "activity": "Push", "exercises": [{"name": "Bench"}, {"name": "Fly"}]},
        {"week_number": 1, "activity": "Walk"},
        {"week_number": 2, "activity": "Push", "exercises": [{"name": "Bench"}]},
    ]
    assert max_week(plan) == 2
    assert plan_summary(plan) == {"weeks": 2, "activities": 3, "exercises": 3}


def test_expand_plan_weeks_replicates_to_target_duration():
    from app.services.ai_service import _expand_plan_weeks, max_week

    sample = [
        {"week_number": 1, "day_of_week": 6, "activity": "Push", "exercises": [{"name": "Bench"}]},
        {"week_number": 1, "day_of_week": 0, "activity": "Pull", "exercises": [{"name": "Row"}]},
    ]
    expanded = _expand_plan_weeks(sample, target_weeks=12)
    assert max_week(expanded) == 12
    assert len(expanded) == 24
    week12 = [x for x in expanded if x["week_number"] == 12]
    assert len(week12) == 2
    assert week12[0]["activity"] == "Push"
    assert week12[0]["exercises"][0]["name"] == "Bench"


def test_parse_plan_items_splits_combined_activities():
    from app.services.ai_service import _parse_plan_items

    # 1. Plus separator
    items = _parse_plan_items([
        {"week_number": 1, "day_of_week": 0, "activity": "Push Day + Walking",
         "exercises": [{"name": "Bench Press"}]},
    ])
    assert len(items) == 2
    names = [i["activity"] for i in items]
    assert names == ["Push Day", "Walking"]
    strength = next(i for i in items if i["activity"] == "Push Day")
    walking = next(i for i in items if i["activity"] == "Walking")
    assert strength["exercises"] and walking["exercises"] == []

    # 2. '&' separator between cardio and walk
    items_hiit = _parse_plan_items([
        {"week_number": 1, "day_of_week": 2, "activity": "HIIT 1 & Recovery Walk",
         "duration_minutes": 75, "exercises": [{"name": "Assault Bike"}]},
    ])
    assert len(items_hiit) == 2
    assert items_hiit[0]["activity"] == "HIIT 1"
    assert items_hiit[1]["activity"] == "Recovery Walk"

    # 3. Muscle groups like 'Push & Abs' should NOT be split into walk
    items_abs = _parse_plan_items([
        {"week_number": 1, "day_of_week": 0, "activity": "Push & Abs",
         "exercises": [{"name": "Bench Press"}, {"name": "Leg Raise"}]},
    ])
    assert len(items_abs) == 1
    assert items_abs[0]["activity"] == "Push & Abs"
    assert len(items_abs[0]["exercises"]) == 2

    # 4. Notes mentioning daily walk should extract an extra Walk entry
    items_notes = _parse_plan_items([
        {"week_number": 1, "day_of_week": 0, "activity": "Pull",
         "notes": "Upper back, lats, and bicep volume. Complete daily 60-min brisk walk separately.",
         "exercises": [{"name": "Lat Pulldown"}]},
    ])
    assert len(items_notes) == 2
    assert items_notes[0]["activity"] == "Pull"
    assert items_notes[1]["activity"] == "Walk - 60 min"
    assert items_notes[1]["duration_minutes"] == 60


@pytest.mark.asyncio
async def test_coach_chat_requires_goal(client: AsyncClient):
    # With no goals, the coach should return 404 without any AI call.
    resp = await client.post("/coach/chat", json={"message": "Hello"})
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_coach_chat_with_goal_returns_message_or_502(client: AsyncClient):
    # When a goal exists, the coach routes to the AI; without an AI_API_KEY we get a 502.
    goal_id = (await client.post("/goals/", json={"title": "G"})).json()["id"]
    resp = await client.post("/coach/chat", json={"goal_id": goal_id, "message": "Hello"})
    assert resp.status_code in (200, 502)


@pytest.mark.asyncio
async def test_weekly_review(client: AsyncClient):
    goal_id = (await client.post("/goals/", json={"title": "G"})).json()["id"]
    resp = await client.get(f"/goals/{goal_id}/insights/weekly")
    assert resp.status_code == 200
    assert "summary" in resp.json()
