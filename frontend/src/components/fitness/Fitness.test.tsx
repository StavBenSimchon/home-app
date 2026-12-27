import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";

import { api, type AIInsight, type Goal, type InsightWindow } from "../../api";
import Fitness from "./Fitness";

const goal: Goal = {
  id: "goal-1",
  title: "Goal",
  description: null,
  metric_name: null,
  current_value: null,
  target_value: null,
  unit: null,
  start_date: "2026-12-27",
  target_date: "2027-03-21",
  created_at: "2026-12-27T00:00:00Z",
  updated_at: "2026-12-27T00:00:00Z",
};

function window(days: number, conclusion: string): InsightWindow {
  return {
    days,
    workouts_logged: days === 7 ? 2 : 4,
    sets_logged: days === 7 ? 12 : 24,
    total_volume_kg: days === 7 ? 1200 : 2400,
    failure_sets: 0,
    avg_rir: 2,
    planned_activities: days,
    completed_activities: days - 1,
    adherence_pct: 85,
    measurements: 2,
    body_change: { weight_kg: -0.5 },
    conclusion,
  };
}

const insight: AIInsight = {
  id: "insight-1",
  goal_id: goal.id,
  kind: "analysis",
  severity: "good",
  title: "Training review",
  body: "Review",
  status: "open",
  created_at: "2026-12-27T12:00:00Z",
  payload: {
    severity: "good",
    headline: "Training review",
    assessment: "7 days and 14 days reviewed.",
    observations: [],
    recommendations: [],
    exercise_notes: [],
    source: "rules",
    metrics: {
      last_7_days: window(7, "7-day Calendar, Workouts, and Progress conclusion."),
      last_14_days: window(14, "14-day Calendar, Workouts, and Progress conclusion."),
    },
  },
};

describe("Fitness insights", () => {
  afterEach(() => vi.restoreAllMocks());

  it("moves analysis into the footer tab and renders both window conclusions", async () => {
    vi.spyOn(api, "listGoals").mockResolvedValue([goal]);
    vi.spyOn(api, "listPlanEntries").mockResolvedValue([]);
    vi.spyOn(api, "listInsights").mockResolvedValue([]);
    const analyze = vi.spyOn(api, "analyzeInsights").mockResolvedValue(insight);

    render(<Fitness />);
    expect(await screen.findByText("Rest day.")).toBeInTheDocument();
    expect(screen.queryByText("Training insights")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "💡 Insights" }));
    expect(await screen.findByText("Training insights")).toBeInTheDocument();
    expect(screen.queryByText("Rest day.")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Analyze 7 & 14 days/ }));

    await waitFor(() => expect(analyze).toHaveBeenCalledWith(goal.id, true));
    expect(await screen.findByText("7-day Calendar, Workouts, and Progress conclusion.")).toBeInTheDocument();
    expect(screen.getByText("14-day Calendar, Workouts, and Progress conclusion.")).toBeInTheDocument();
    expect(screen.getByText("Last 7 days")).toBeInTheDocument();
    expect(screen.getByText("Last 14 days")).toBeInTheDocument();
  });
});
