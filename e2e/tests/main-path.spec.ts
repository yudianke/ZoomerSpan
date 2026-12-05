import { expect, test } from "@playwright/test";

// Main path: home -> upload the sample lesson -> series page -> generate -> read the comic -> answer the quiz.
// Works against both document backends (in-browser mock, or the real /api/documents), so it keeps
// running while the backend catches up. Selectors use roles and visible text only.
test("a learner can upload a lesson, read its comic and answer the quiz", async ({ page }) => {
  const problems: string[] = [];
  page.on("pageerror", (e) => problems.push(`pageerror: ${e.message}`));

  await test.step("home page shows the bookshelf and upload card", async () => {
    await page.goto("/");
    await expect(page.getByRole("heading", { name: "Add a document" })).toBeVisible();
  });

  await test.step("upload the sample lesson", async () => {
    await page.getByRole("button", { name: /Add the sample lesson/ }).click();
    await page.waitForURL(/\/doc\/[^/]+$/);
  });

  await test.step("series page: pick a learning mode and start", async () => {
    const free = page.getByRole("button", { name: /Free mode/ });
    if (await free.isVisible().catch(() => false)) await free.click();
    await page.getByRole("link", { name: /^(Start|Continue) learning/ }).click();
    await page.waitForURL(/\/doc\/[^/]+\/section\/[^/]+$/);
  });

  await test.step("generate the lesson as a comic", async () => {
    const generate = page.getByRole("button", { name: "Generate this lesson" });
    if (await generate.isVisible({ timeout: 10_000 }).catch(() => false)) await generate.click();
    await expect(page.getByRole("region", { name: "End of lesson" })).toBeAttached({ timeout: 90_000 });
  });

  await test.step("read the comic panels", async () => {
    await expect(page.getByRole("link", { name: "Back to the series" }).first()).toBeVisible();
    await expect(page.locator("[data-page]").first()).toBeVisible();
  });

  await test.step("answer the quiz", async () => {
    const quiz = page.getByRole("region", { name: "End of lesson" });
    await quiz.getByRole("heading", { name: "Checkpoint" }).scrollIntoViewIfNeeded();
    await quiz.getByRole("radio").first().check();
    await quiz.getByRole("button", { name: "Submit answer" }).click();
    await expect(quiz.getByRole("status").filter({ hasText: /Correct!|Not quite/ })).toBeVisible({ timeout: 60_000 });
  });

  expect(problems, "uncaught browser errors").toEqual([]);
});
