import assert from "node:assert/strict";

const baseURL = (process.env.API_BASE_URL ?? "http://127.0.0.1:8000").replace(/\/$/, "");
const expectedModel = process.env.EXPECTED_AI_MODEL ?? "e2e-model";

async function request(path, { method = "GET", body, expected = 200 } = {}) {
  const response = await fetch(`${baseURL}${path}`, {
    method,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const text = await response.text();
  let data = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = text;
    }
  }
  assert.equal(
    response.status,
    expected,
    `${method} ${path} returned ${response.status}: ${text.slice(0, 500)}`,
  );
  return data;
}

function pass(message) {
  console.log(`PASS ${message}`);
}

let goalId;
try {
  const root = await request("/");
  assert.equal(root.status, "ok");
  pass("GET /");

  // Fresh-data contract: no goals, Scribd jobs, or downloaded files may exist.
  assert.deepEqual(await request("/api/goals/"), []);
  assert.deepEqual(await request("/api/scribd/jobs"), []);
  assert.deepEqual(await request("/api/scribd/files"), []);
  const settings = await request("/api/settings/ai");
  assert.equal(settings.model, expectedModel);
  pass("fresh goals, AI settings, and empty Scribd jobs/files via /api");

  const questionBody = await request("/api/ai/questions", {
    method: "POST",
    body: { prompt: "Synthetic release-candidate goal" },
  });
  assert.ok(Array.isArray(questionBody.questions));
  assert.ok(questionBody.questions.length >= 1);
  const question = questionBody.questions[0];
  pass("AI questions");

  const created = await request("/api/ai/plan", {
    method: "POST",
    body: {
      prompt: "Synthetic release-candidate goal",
      qa: [{ question, answer: "One flexible session this week" }],
    },
  });
  goalId = created.goal.id;
  assert.equal(created.goal.title, "E2E Flexible Goal");
  assert.equal(created.entries.length, 1);
  assert.equal(created.entries[0].day_of_week, null);
  assert.equal(created.entries[0].activity, "E2E Flexible Strength");
  assert.equal(created.entries[0].exercises.length, 1);
  const entryId = created.entries[0].id;
  const exerciseId = created.entries[0].exercises[0].id;
  pass("AI plan creation with flexible current-week entry");

  const goals = await request("/api/goals/");
  assert.ok(goals.some((goal) => goal.id === goalId));
  const persistedGoal = await request(`/api/goals/${goalId}`);
  assert.equal(persistedGoal.ai_response.goal.title, "E2E Flexible Goal");
  const entries = await request(`/api/goals/${goalId}/plans/`);
  assert.equal(entries.length, 1);
  assert.equal(entries[0].id, entryId);
  assert.equal(entries[0].exercises[0].id, exerciseId);
  pass("goal, raw AI response, plan, and exercise persistence");

  const coach = await request("/api/coach/chat", {
    method: "POST",
    body: { goal_id: goalId, message: "Keep this plan", history: [] },
  });
  assert.equal(coach.type, "message");
  assert.equal(coach.message, "E2E coach reply: keep the current plan.");
  pass("coach chat plain message");

  const performedAt = new Date().toISOString().slice(0, 10);
  const workout = await request(`/api/goals/${goalId}/sessions/entries/${entryId}`, {
    method: "POST",
    body: { performed_at: performedAt },
    expected: 201,
  });
  const sessionId = workout.id;
  const finished = await request(
    `/api/goals/${goalId}/sessions/${sessionId}/exercises/${exerciseId}/finish`,
    {
      method: "POST",
      body: {
        sets: [
          {
            exercise_id: exerciseId,
            set_number: 1,
            weight: 40,
            reps: 8,
            rir: 2,
            completed: true,
          },
        ],
      },
    },
  );
  assert.ok(finished.exercise_logs[0].completed_at);
  const completed = await request(
    `/api/goals/${goalId}/sessions/${sessionId}/complete`,
    { method: "POST" },
  );
  assert.equal(completed.status, "completed");
  const completedEntry = await request(`/api/goals/${goalId}/plans/${entryId}`);
  assert.equal(completedEntry.completed, true);
  pass("workout exercise finish and session completion");

  const insight = await request(`/api/goals/${goalId}/insights/analyze?force=true`, {
    method: "POST",
  });
  assert.equal(insight.kind, "analysis");
  assert.equal(insight.payload.source, "ai");
  assert.equal(
    insight.payload.assessment,
    "Deterministic AI assessment for the release-candidate smoke test.",
  );
  pass("training analysis persists insights source=ai");

  const finalized = await request("/api/ai/continue", {
    method: "POST",
    body: {
      goal_id: goalId,
      prompt: "Apply the discussed refinement",
      finalize: true,
      history: [],
    },
  });
  assert.equal(finalized.type, "finalized");
  const finalizedGoal = await request(`/api/goals/${goalId}`);
  assert.equal(finalizedGoal.ai_response.goal.title, "E2E Finalized Goal");
  assert.equal(finalizedGoal.ai_response.plan[0].day_of_week, null);
  pass("refinement finalize and persistence");
} finally {
  if (goalId) {
    await request(`/api/goals/${goalId}`, { method: "DELETE", expected: 204 });
    assert.deepEqual(await request("/api/goals/"), []);
    console.log("PASS test goal cleanup");
  }
}
