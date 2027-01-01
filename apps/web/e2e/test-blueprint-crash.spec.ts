import { test, expect, Page } from "@playwright/test";

const BASE_URL = "http://localhost:3000";
const API_BASE = "http://localhost:8000/api/v1";

test("Blueprint crash reproduction - with cached blueprint", async ({
  page,
}) => {
  const errors: string[] = [];
  const warnings: string[] = [];
  const failedRequests: any[] = [];
  let pageError: string | null = null;

  page.on("console", (m) => {
    if (m.type() === "error") errors.push(m.text());
    if (m.type() === "warning") warnings.push(m.text());
  });

  page.on("pageerror", (e) => {
    pageError = e.message;
    errors.push(`[PAGE ERROR] ${e.message}`);
  });

  page.on("response", (res) => {
    if (res.url().includes("/api/") && !res.ok()) {
      failedRequests.push({
        method: res.request().method(),
        url: res.url(),
        status: res.status(),
      });
    }
  });

  // Get ready repos from API
  const reposRes = await page.request.get(`${API_BASE}/repos`);
  const { items } = await reposRes.json();
  const readyRepos = items.filter((r: any) => r.status === "ready");

  console.log(`[INFO] Ready repos: ${readyRepos.length}`);

  // First generate blueprint for fastapi (which has 3139 files)
  const fastapiRepo = readyRepos.find(
    (r: any) => r.id === "37af9426-3a4d-437e-8748-c9e30440aa60"
  );
  if (fastapiRepo) {
    console.log(`[GENERATE] Generating blueprint for ${fastapiRepo.name}...`);
    const genRes = await page.request.post(
      `${API_BASE}/repos/${fastapiRepo.id}/blueprint/generate`,
      {
        data: { include_llm_enhancement: false },
        timeout: 300000,
      }
    );
    console.log(`[GENERATE] Status: ${genRes.status()}`);
    if (!genRes.ok()) {
      const err = await genRes.json().catch(() => ({}));
      console.log(`[GENERATE] Error: ${JSON.stringify(err)}`);
    } else {
      console.log(`[GENERATE] Success!`);
    }
  }

  // Test ALL ready repos including fastapi
  for (const repo of readyRepos) {
    console.log(`\n[TEST] Testing Blueprint for ${repo.name} (${repo.id})`);

    // Navigate to repo overview first
    await page.goto(`${BASE_URL}/repos/${repo.id}`, {
      waitUntil: "networkidle",
    });
    await page.waitForTimeout(2000);

    // Navigate to Blueprint page
    const blueprintUrl = `${BASE_URL}/repos/${repo.id}/blueprint`;
    console.log(`[NAV] ${blueprintUrl}`);

    const response = await page.goto(blueprintUrl, {
      waitUntil: "networkidle",
    });
    console.log(`[HTTP] Status: ${response?.status()}`);

    await page.waitForTimeout(5000); // Give more time for rendering

    // Check for Application Error
    const bodyText = await page.locator("body").textContent();
    const hasAppError = bodyText?.includes("Application Error") ?? false;
    const hasError = bodyText?.toLowerCase().includes("error") ?? false;

    console.log(`[RESULT] App Error: ${hasAppError}, Error text: ${hasError}`);
    console.log(`[RESULT] Content length: ${bodyText?.trim().length ?? 0}`);

    if (hasAppError) {
      console.log(`[CRASH REPRODUCED] Application Error on ${repo.name}`);
      await page.screenshot({
        path: `blueprint-crash-${repo.name}.png`,
        fullPage: true,
      });
      break;
    }

    // Check for expected Blueprint content
    const hasBlueprintTitle = await page
      .locator("text=Repository Reconstruction Blueprint")
      .first()
      .isVisible()
      .catch(() => false);
    console.log(`[VERIFY] Blueprint title visible: ${hasBlueprintTitle}`);

    // Check specific sections
    const sections = [
      "Repository Overview",
      "Architecture Analysis",
      "Technology Stack",
      "Business Domains",
      "Service Architecture",
      "Core Workflows",
      "API Specification",
      "Database Schema",
      "Configuration Map",
      "Security Considerations",
      "Blueprint Confidence",
      "Reconstruction Build Plan",
      "Repository Risks",
      "Gap Analysis",
      "AI Rebuild Prompts",
      "Evidence Report",
    ];

    for (const section of sections) {
      const visible = await page
        .locator(`text=${section}`)
        .first()
        .isVisible()
        .catch(() => false);
      if (visible) console.log(`  [SECTION] ${section}: VISIBLE`);
    }

    // Check console errors
    const newErrors = errors.filter(
      (e) =>
        e.includes(repo.id) ||
        e.includes("blueprint") ||
        e.includes("Blueprint") ||
        e.includes("Cannot read") ||
        e.includes("undefined") ||
        e.includes("null")
    );
    if (newErrors.length) {
      console.log(`[CONSOLE ERRORS] ${newErrors.slice(0, 5).join("; ")}`);
    }

    // Check failed requests
    const newFailed = failedRequests.filter((r) => r.url.includes(repo.id));
    if (newFailed.length) {
      console.log(
        `[FAILED REQUESTS] ${newFailed.map((r) => `${r.method} ${r.url} -> ${r.status}`).join("; ")}`
      );
    }

    await page.screenshot({
      path: `blueprint-${repo.name}.png`,
      fullPage: true,
    });
  }

  console.log("\n=== SUMMARY ===");
  console.log(`Total console errors: ${errors.length}`);
  console.log(`Total warnings: ${warnings.length}`);
  console.log(`Total failed requests: ${failedRequests.length}`);
  console.log(`Page errors: ${pageError ? "YES" : "NO"}`);

  if (errors.length > 0) {
    console.log("\nAll errors:");
    errors.slice(0, 20).forEach((e) => console.log(`  - ${e}`));
  }

  if (failedRequests.length > 0) {
    console.log("\nFailed requests:");
    failedRequests.forEach((r) =>
      console.log(`  - ${r.method} ${r.url} -> ${r.status}`)
    );
  }
});
