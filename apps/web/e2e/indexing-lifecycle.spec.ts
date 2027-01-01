import { expect, test } from "@playwright/test";

const apiBase = process.env.API_BASE_URL || "http://localhost:8000/api/v1";
const fixtureUrl = "https://github.com/octocat/Spoon-Knife";

test.describe.configure({ retries: 0 });

test("fresh repository reaches ready and the overview updates without a reload", async ({
  page,
  request,
}) => {
  // The CI workflow supplies a fresh, isolated database. Use a real small public
  // repository so the worker, database, API and browser are all exercised.
  const response = await request.post(`${apiBase}/repos`, {
    data: { repo_url: fixtureUrl },
  });
  expect(response.status(), await response.text()).toBe(202);
  const repo = await response.json();
  expect(repo.id).toBeTruthy();

  await page.goto(`/repos/${repo.id}`);
  await expect(
    page.getByRole("heading", { name: "Spoon-Knife" })
  ).toBeVisible();

  // The header is an SSR snapshot; the Status summary card is updated by the
  // browser polling loop. Assert this card, not just the backend status.
  const statusCard = page.getByText("Status", { exact: true }).locator("..");
  await expect(statusCard).toHaveText(/Status\s*ready/i, { timeout: 150_000 });

  const final = await request.get(`${apiBase}/repos/${repo.id}`);
  expect(final.ok(), await final.text()).toBeTruthy();
  const indexed = await final.json();
  expect(indexed.status).toBe("ready");
  expect(indexed.total_files).toBeGreaterThan(0);
  await expect(page).toHaveURL(new RegExp(`/repos/${repo.id}$`));
  await expect(page.getByText("System Recovery Required")).toHaveCount(0);

  // Returning to the overview should not restore a stale indexing snapshot.
  await page.reload();
  await expect(statusCard).toHaveText(/Status\s*ready/i);
});
