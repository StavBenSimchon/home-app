import { expect, test } from "@playwright/test";

test("dashboard, fitness onboarding, and visible Calendar entry", async ({ page, request }) => {
  const initialGoals = await (await request.get("/api/goals/")).json();
  expect(initialGoals).toEqual([]);

  try {
    await page.goto("/");
    await expect(page.getByRole("heading", { name: "Home", exact: true })).toBeVisible();
    await page.getByRole("button", { name: /Fitness/ }).click();
    await expect(page).toHaveURL(/\/fitness$/);
    await expect(page.getByRole("heading", { name: "Fitness", exact: true })).toBeVisible();

    await page.getByRole("button", { name: "Start onboarding →", exact: true }).click();
    await page.getByPlaceholder(
      "e.g. Lose body fat from 25% to 15% while building muscle, training 4x/week",
      { exact: true },
    ).fill("Synthetic browser onboarding goal");
    await page.getByRole("button", { name: "Let's go →", exact: true }).click();
    await expect(page.getByText("Question 1 of 1", { exact: true })).toBeVisible();
    await page.getByPlaceholder("Your answer…", { exact: true }).fill("One flexible session");
    const planResponse = page.waitForResponse(
      (response) => response.url().includes("/api/ai/plan") && response.request().method() === "POST",
    );
    await page.getByRole("button", { name: "Next", exact: true }).click();
    expect((await planResponse).ok()).toBeTruthy();

    await page.getByRole("button", { name: /Calendar/ }).click();
    await expect(page.getByText("E2E Flexible Strength", { exact: true }).first()).toBeVisible();

    await page.getByRole("button", { name: /Workout/ }).click();
    await expect(page.getByText(/Permanent training history/)).toBeVisible();
    await page.getByRole("button", { name: /Progress/ }).click();
    await expect(page.getByText("Body metrics", { exact: true })).toBeVisible();
  } finally {
    // Keep subsequent runs fresh without deleting unrelated goals.
    const goals = await (await request.get("/api/goals/")).json();
    for (const goal of goals) {
      if (goal.title === "E2E Flexible Goal") {
        const response = await request.delete(`/api/goals/${goal.id}`);
        expect(response.status()).toBe(204);
      }
    }
  }
});
