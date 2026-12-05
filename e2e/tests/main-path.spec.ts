import { expect, test } from "@playwright/test";

// Main path: home -> upload the sample lesson -> series page -> generate -> read the comic -> answer a quiz question.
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
    // Challenge mode: the lesson only counts as done after its quiz is passed, so reaching the end page does not
    // open the "Module cleared" overlay over the quiz (Free mode shows it as soon as the last panel is read).
    // A freshly uploaded document always asks for a mode first (wait for the page to load; "Start learning" only shows after).
    await page.getByRole("radio", { name: /Challenge mode/ }).click();
    // Confirm the mode if the page asks for it, then follow the "Continue learning" card into the lesson.
    const confirm = page.getByRole("button", { name: /^Start learning/ });
    if (await confirm.isVisible()) await confirm.click();
    await page.getByRole("region", { name: "Continue learning" }).getByRole("link").first().click();
    await page.waitForURL(/\/doc\/[^/]+\/section\/[^/]+$/);
  });

  await test.step("generate the lesson as a comic", async () => {
    const generate = page.getByRole("button", { name: "Generate this lesson" });
    const end = page.getByRole("region", { name: "End of lesson" });
    // The lesson may already be cached, or still loading: wait for whichever shows up first.
    await expect(generate.or(end)).toBeVisible({ timeout: 30_000 }).catch(() => {});
    if (await generate.isVisible()) await generate.click();
    await expect(page.getByRole("region", { name: "End of lesson" })).toBeAttached({ timeout: 90_000 });
    // In Challenge mode the module must not be cleared before the quiz is passed. A "Module cleared" overlay here
    // covers the quiz and its buttons only leave the page, so fail with a clear reason instead of a click timeout.
    await page.waitForTimeout(2_000);
    await expect(page.getByRole("region", { name: "Module complete" }), "Module cleared overlay appeared before the quiz was answered").toBeHidden();
  });

  await test.step("read the comic panels", async () => {
    await expect(page.getByRole("link", { name: "Back to the series" }).first()).toBeVisible();
    await expect(page.locator("[data-page]").first()).toBeVisible();
  });

  await test.step("answer a quiz question", async () => {
    const end = page.getByRole("region", { name: "End of lesson" });
    const start = end.getByRole("button", { name: "Start quiz" });
    await start.scrollIntoViewIfNeeded();
    await start.click();
    // The first question can be any type (choice, true/false, ordering, matching, short answer): answer whichever one is shown.
    const check = end.getByRole("button", { name: "Check answer" });
    await expect(check).toBeVisible({ timeout: 30_000 });
    const radios = end.getByRole("radio");
    const text = end.getByRole("textbox", { name: "Your answer" });
    const selects = end.getByRole("combobox");
    if ((await radios.count()) > 0) await radios.first().click();
    else if (await text.isVisible()) await text.fill("Energy equals power multiplied by time.");
    else for (let i = 0; i < (await selects.count()); i++) await selects.nth(i).selectOption({ index: 1 });
    await check.click();
    await expect(end.getByRole("status").filter({ hasText: /Correct!|Not quite/ })).toBeVisible({ timeout: 30_000 });
    await expect(end.getByRole("button", { name: "Next" })).toBeVisible();
  });

  expect(problems, "uncaught browser errors").toEqual([]);
});
