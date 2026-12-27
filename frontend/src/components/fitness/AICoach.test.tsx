import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";

import { api, type Goal } from "../../api";
import AICoach from "./AICoach";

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

function mockCoach() {
  vi.spyOn(api, "coachHistory").mockResolvedValue([]);
  vi.spyOn(api, "generateInsights").mockResolvedValue({ type: "none", insights: [] });
  vi.spyOn(api, "coachClearHistory").mockResolvedValue({ ok: true });
}

describe("AI Coach controls", () => {
  afterEach(() => vi.restoreAllMocks());

  it("deletes saved history when starting a new conversation", async () => {
    mockCoach();
    const clear = vi.spyOn(api, "coachClearHistory");
    vi.spyOn(window, "confirm").mockReturnValue(true);
    render(<AICoach goal={goal} onPlanUpdated={vi.fn()} />);

    fireEvent.click(screen.getByRole("button", { name: "New conversation" }));

    await waitFor(() => expect(clear).toHaveBeenCalledWith("goal-1"));
    expect(await screen.findByText("Conversation cleared. Your next message starts fresh.")).toBeInTheDocument();
  });

  it("keeps normal finalize future-only", async () => {
    mockCoach();
    const finalize = vi.spyOn(api, "coachFinalize").mockResolvedValue({
      type: "finalized",
      summary: { weeks: 12, activities: 14, exercises: 36 },
    });
    render(<AICoach goal={goal} onPlanUpdated={vi.fn()} />);

    fireEvent.click(screen.getByRole("button", { name: "Finalize plan → update future calendar" }));

    await waitFor(() => expect(finalize).toHaveBeenCalledWith(
      "goal-1",
      expect.stringContaining("Preserve past calendar entries"),
      [],
      { replaceMode: "future_only", restart: false },
    ));
  });

  it("requires confirmation and sends an explicit full restart", async () => {
    mockCoach();
    const finalize = vi.spyOn(api, "coachFinalize").mockResolvedValue({
      type: "finalized",
      summary: { weeks: 12, activities: 14, exercises: 36 },
    });
    vi.spyOn(window, "confirm").mockReturnValue(true);
    render(<AICoach goal={goal} onPlanUpdated={vi.fn()} />);

    fireEvent.click(screen.getByRole("button", { name: "Start fresh from Week 1 → replace entire calendar" }));

    await waitFor(() => expect(finalize).toHaveBeenCalledWith(
      "goal-1",
      expect.stringContaining("Replace the entire calendar"),
      [],
      { replaceMode: "full", restart: true },
    ));
    expect(window.confirm).toHaveBeenCalledWith(expect.stringContaining("Logged workout history will be preserved"));
  });

  it("edits and saves a free-text OpenRouter model", async () => {
    vi.spyOn(api, "getAISettings").mockResolvedValue({ model: "mistralai/mistral-5-flash" });
    const update = vi.spyOn(api, "updateAISettings").mockResolvedValue({ model: "qwen/qwen4-max" });
    render(<AICoach goal={null} onPlanUpdated={vi.fn()} />);

    fireEvent.click(screen.getByRole("button", { name: "⚙️ Settings" }));
    const input = await screen.findByLabelText("OpenRouter model");
    await waitFor(() => expect(input).toHaveValue("mistralai/mistral-5-flash"));
    fireEvent.change(input, { target: { value: "qwen/qwen4-max" } });
    fireEvent.click(screen.getByRole("button", { name: "Save model" }));

    await waitFor(() => expect(update).toHaveBeenCalledWith("qwen/qwen4-max"));
    expect(await screen.findByText("Model saved. New AI requests will use it.")).toBeInTheDocument();
  });
});
