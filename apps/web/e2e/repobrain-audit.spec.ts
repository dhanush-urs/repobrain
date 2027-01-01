/**
 * RepoBrain Frontend E2E Audit — Phase 4I
 * Full UI Validation + Output Verification + Bug Report
 * DO NOT MODIFY PRODUCTION CODE.
 */
import { test, expect, Page } from "@playwright/test";
import * as fs from "fs";
import * as path from "path";

const BASE_URL = process.env.BASE_URL || "http://localhost:3000";
const API_BASE = "http://localhost:8000/api/v1";
const SCREENSHOT_DIR = path.join(
  __dirname,
  "../artifacts/playwright/screenshots"
);
const LOG_DIR = path.join(__dirname, "../artifacts/playwright/logs");

for (const dir of [SCREENSHOT_DIR, LOG_DIR]) {
  if (!fs.existsSync(dir)) fs.mkdirSync(dir, { recursive: true });
}

async function ss(page: Page, name: string): Promise<string> {
  const fp = path.join(
    SCREENSHOT_DIR,
    `${Date.now()}-${name.replace(/[^a-z0-9_-]/gi, "_")}.png`
  );
  await page.screenshot({ path: fp, fullPage: true });
  return fp;
}

let READY_ID = "";
let READY_NAME = "";

// ── A: APPLICATION STARTUP ───────────────────────────────────────────────────
test.describe("A: Application Startup", () => {
  test("A-01: Frontend responds HTTP 200", async ({ page }) => {
    const t0 = Date.now();
    const res = await page.goto(BASE_URL, { waitUntil: "networkidle" });
    console.log(`[METRIC] Frontend load: ${Date.now() - t0}ms`);
    expect(res?.status()).toBe(200);
    await ss(page, "A-01-startup");
  });

  test("A-02: Backend health endpoint OK", async ({ request }) => {
    const res = await request.get(`${API_BASE}/health`);
    expect(res.status()).toBe(200);
    const body = await res.json();
    expect(body.status).toBe("ok");
    console.log(`[PASS] Backend health: ${JSON.stringify(body)}`);
  });

  test("A-03: Repos API responds with items array", async ({ request }) => {
    const res = await request.get(`${API_BASE}/repos`);
    expect(res.status()).toBe(200);
    const body = await res.json();
    expect(Array.isArray(body.items)).toBe(true);
    console.log(`[PASS] Repos: ${body.total} total`);
  });
});

// ── B: LANDING PAGE ──────────────────────────────────────────────────────────
test.describe("B: Landing Page", () => {
  test("B-01: Landing page loads, H1 visible, no blank screen", async ({
    page,
  }) => {
    const errors: string[] = [];
    page.on("console", (m) => {
      if (m.type() === "error") errors.push(m.text());
    });
    await page.goto(BASE_URL, { waitUntil: "networkidle" });
    const body = await page.locator("body").textContent();
    expect(body?.trim().length ?? 0).toBeGreaterThan(0);
    const h1 = page.locator("h1").first();
    await expect(h1).toBeVisible();
    console.log(`[INFO] H1: "${await h1.textContent()}"`);
    console.log(`[METRIC] Console errors: ${errors.length}`);
    if (errors.length)
      console.log(`[WARN] ${JSON.stringify(errors.slice(0, 5))}`);
    await ss(page, "B-01-landing");
  });

  test("B-02: Repository input form visible and focusable", async ({
    page,
  }) => {
    await page.goto(BASE_URL, { waitUntil: "networkidle" });
    const input = page.locator("input").first();
    await expect(input).toBeVisible();
    await input.click();
    await expect(input).toBeFocused();
    await ss(page, "B-02-input-form");
  });

  test("B-03: RECENT REPOSITORIES section renders", async ({ page }) => {
    await page.goto(BASE_URL, { waitUntil: "networkidle" });
    const section = page.getByText(/recent repositories/i);
    await expect(section).toBeVisible();
    await ss(page, "B-03-recent-repos");
  });

  test("B-04: Repo cards match API response", async ({ page, request }) => {
    const apiRes = await request.get(`${API_BASE}/repos`);
    const { items } = await apiRes.json();
    if (!items?.length) {
      test.skip();
      return;
    }
    const ready = items.find((r: any) => r.status === "ready");
    if (ready) {
      READY_ID = ready.id;
      READY_NAME = ready.name;
    }
    await page.goto(BASE_URL, { waitUntil: "networkidle" });
    if (ready) {
      const card = page.locator(`a[href*="${ready.id}"]`).first();
      await expect(card).toBeVisible();
      const cardText = await card.textContent();
      const showsStatus = cardText?.toLowerCase().includes(ready.status);
      console.log(
        `[VERIFY] Card for ${ready.id} shows status "${ready.status}": ${showsStatus ? "MATCH" : "MISMATCH"}`
      );
    }
    await ss(page, "B-04-repo-cards");
  });

  test("B-05: No broken images on landing page", async ({ page }) => {
    const broken: string[] = [];
    page.on("response", (res) => {
      if (res.request().resourceType() === "image" && !res.ok())
        broken.push(res.url());
    });
    await page.goto(BASE_URL, { waitUntil: "networkidle" });
    if (broken.length)
      console.log(`[FAIL] Broken images: ${JSON.stringify(broken)}`);
    else console.log("[PASS] No broken images");
    expect(broken).toHaveLength(0);
  });

  test("B-06: No horizontal overflow at 1440px", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(BASE_URL, { waitUntil: "networkidle" });
    const overflow = await page.evaluate(
      () => document.body.scrollWidth > window.innerWidth
    );
    if (overflow) console.log("[FAIL] Horizontal overflow at 1440px");
    else console.log("[PASS] No horizontal overflow");
    await ss(page, "B-06-overflow-check");
  });
});

// ── C: REPOSITORY INPUT ──────────────────────────────────────────────────────
test.describe("C: Repository Input", () => {
  test("C-01: Submit button disabled with empty input", async ({ page }) => {
    await page.goto(BASE_URL, { waitUntil: "networkidle" });
    const btn = page
      .locator(
        "button[type='submit'], button:has-text('Index'), button:has-text('Add')"
      )
      .first();
    if ((await btn.count()) === 0) {
      console.log("[BLOCKED] No submit button");
      return;
    }
    const disabled = await btn.isDisabled();
    console.log(`[INFO] Submit disabled with empty input: ${disabled}`);
    if (!disabled) {
      await btn.click();
      await page.waitForTimeout(500);
      const err = page.locator("[role='alert'], [class*='error']");
      if (await err.count())
        console.log(
          `[PASS] Validation shown: "${await err.first().textContent()}"`
        );
    } else {
      console.log("[PASS] Submit correctly disabled");
    }
    await ss(page, "C-01-empty-input");
  });

  test("C-02: Invalid URL shows error state", async ({ page }) => {
    await page.goto(BASE_URL, { waitUntil: "networkidle" });
    const input = page.locator("input").first();
    if ((await input.count()) === 0) {
      console.log("[BLOCKED] No input");
      return;
    }
    await input.fill("not-a-url");
    await page.keyboard.press("Enter");
    await page.waitForTimeout(1000);
    const err = page.locator(
      "[role='alert'], [class*='error'], [class*='invalid']"
    );
    const hasErr = (await err.count()) > 0;
    console.log(`[INFO] Error shown for invalid URL: ${hasErr}`);
    await ss(page, "C-02-invalid-url");
  });

  test("C-03: Valid URL triggers API request", async ({ page }) => {
    const posts: string[] = [];
    page.on("request", (req) => {
      if (req.method() === "POST" && req.url().includes("/api/v1/repos"))
        posts.push(req.url());
    });
    await page.goto(BASE_URL, { waitUntil: "networkidle" });
    const input = page.locator("input").first();
    if ((await input.count()) === 0) {
      console.log("[BLOCKED] No input");
      return;
    }
    await input.fill("https://github.com/playwright-qa-test/dummy-repo");
    await page.keyboard.press("Enter");
    await page.waitForTimeout(2000);
    console.log(`[INFO] POST /api/v1/repos triggered: ${posts.length > 0}`);
    await ss(page, "C-03-submit-trigger");
  });
});

// ── D-E: REPOSITORY OVERVIEW ─────────────────────────────────────────────────
test.describe("D-E: Repository Overview", () => {
  test.beforeEach(async ({ request }) => {
    const res = await request.get(`${API_BASE}/repos`);
    const { items } = await res.json();
    const r = items?.find((x: any) => x.status === "ready");
    if (r) {
      READY_ID = r.id;
      READY_NAME = r.name;
    }
  });

  test("D-01: Overview page loads for ready repo", async ({ page }) => {
    if (!READY_ID) {
      test.skip();
      return;
    }
    const errors: string[] = [];
    page.on("console", (m) => {
      if (m.type() === "error") errors.push(m.text());
    });
    const t0 = Date.now();
    await page.goto(`${BASE_URL}/repos/${READY_ID}`, {
      waitUntil: "networkidle",
    });
    console.log(
      `[METRIC] Overview load: ${Date.now() - t0}ms, console errors: ${errors.length}`
    );
    if (errors.length)
      console.log(`[ERRORS] ${JSON.stringify(errors.slice(0, 5))}`);
    const body = await page.locator("body").textContent();
    expect(body?.trim().length ?? 0).toBeGreaterThan(0);
    await ss(page, "D-01-overview");
  });

  test("D-02: Repo name from API is visible on overview", async ({
    page,
    request,
  }) => {
    if (!READY_ID) {
      test.skip();
      return;
    }
    const apiRes = await request.get(`${API_BASE}/repos/${READY_ID}`);
    const repo = await apiRes.json();
    await page.goto(`${BASE_URL}/repos/${READY_ID}`, {
      waitUntil: "networkidle",
    });
    const parts = repo.repo_url?.split("/").filter(Boolean) ?? [];
    const name = parts[parts.length - 1]?.replace(/\.git$/, "");
    if (name) {
      const el = page.getByText(name, { exact: false }).first();
      const visible = await el.isVisible().catch(() => false);
      console.log(
        `[VERIFY] Repo name "${name}" visible: ${visible ? "MATCH" : "MISSING"}`
      );
      if (!visible) console.log("[FAIL] Repo name not found on overview");
    }
    await ss(page, "D-02-repo-name");
  });

  test("D-03: Insights API data matches overview display", async ({
    page,
    request,
  }) => {
    if (!READY_ID) {
      test.skip();
      return;
    }
    const insRes = await request.get(
      `${API_BASE}/repos/${READY_ID}/overview-insights`
    );
    const ins = insRes.ok() ? await insRes.json() : null;
    await page.goto(`${BASE_URL}/repos/${READY_ID}`, {
      waitUntil: "networkidle",
    });
    await page.waitForTimeout(3000);
    if (!ins) {
      console.log("[UNVERIFIED] Insights API non-OK");
      return;
    }
    console.log(
      `[BACKEND] totalFiles=${ins.totalFiles}, primaryFramework=${ins.primaryFramework}`
    );
    if (ins.totalFiles > 0) {
      const shown = await page
        .getByText(ins.totalFiles.toString(), { exact: false })
        .first()
        .isVisible()
        .catch(() => false);
      console.log(
        `[VERIFY] totalFiles ${ins.totalFiles} shown: ${shown ? "MATCH" : "MISSING"}`
      );
    }
    if (ins.languages?.[0]?.name) {
      const lang = ins.languages[0].name;
      const shown = await page
        .getByText(lang, { exact: false })
        .first()
        .isVisible()
        .catch(() => false);
      console.log(
        `[VERIFY] Primary lang "${lang}" shown: ${shown ? "MATCH" : "MISSING"}`
      );
    }
    await ss(page, "D-03-insights");
  });

  test("D-04: Stack detection section renders", async ({ page, request }) => {
    if (!READY_ID) {
      test.skip();
      return;
    }
    const insRes = await request.get(
      `${API_BASE}/repos/${READY_ID}/overview-insights`
    );
    const ins = insRes.ok() ? await insRes.json() : null;
    await page.goto(`${BASE_URL}/repos/${READY_ID}`, {
      waitUntil: "networkidle",
    });
    await page.waitForTimeout(3000);
    if (ins?.primaryFramework) {
      const shown = await page
        .getByText(ins.primaryFramework, { exact: false })
        .first()
        .isVisible()
        .catch(() => false);
      console.log(
        `[VERIFY] Framework "${ins.primaryFramework}" shown: ${shown ? "MATCH" : "MISSING"}`
      );
    }
    await ss(page, "D-04-stack");
  });

  test("D-05: Language distribution chart renders", async ({ page }) => {
    if (!READY_ID) {
      test.skip();
      return;
    }
    await page.goto(`${BASE_URL}/repos/${READY_ID}`, {
      waitUntil: "networkidle",
    });
    await page.waitForTimeout(3000);
    const svgs = await page.locator("svg").count();
    console.log(`[INFO] SVG elements: ${svgs}`);
    const langDist = await page
      .getByText(/language distribution/i)
      .first()
      .isVisible()
      .catch(() => false);
    console.log(`[VERIFY] Language Distribution visible: ${langDist}`);
    await ss(page, "D-05-lang-chart");
  });

  test("D-06: Pipeline timeline renders", async ({ page }) => {
    if (!READY_ID) {
      test.skip();
      return;
    }
    await page.goto(`${BASE_URL}/repos/${READY_ID}`, {
      waitUntil: "networkidle",
    });
    await page.waitForTimeout(2000);
    const timeline = page
      .locator("[class*='pipeline'], [class*='Pipeline'], [class*='timeline']")
      .first();
    const visible = await timeline.isVisible().catch(() => false);
    console.log(`[VERIFY] Pipeline timeline visible: ${visible}`);
    await ss(page, "D-06-pipeline");
  });
});

// ── F: ARCHITECTURE VERIFICATION ────────────────────────────────────────────
test.describe("F: Architecture & Repo Type", () => {
  test("F-01: Backend repoType vs frontend display", async ({
    page,
    request,
  }) => {
    const reposRes = await request.get(`${API_BASE}/repos`);
    const { items } = await reposRes.json();
    const r = items?.find((x: any) => x.status === "ready");
    if (!r) {
      test.skip();
      return;
    }
    const insRes = await request.get(
      `${API_BASE}/repos/${r.id}/overview-insights`
    );
    const ins = insRes.ok() ? await insRes.json() : null;
    console.log(
      `[BACKEND] repoType=${ins?.repoType}, arch=${ins?.architecturePattern}, fw=${ins?.primaryFramework}`
    );
    await page.goto(`${BASE_URL}/repos/${r.id}`, { waitUntil: "networkidle" });
    await page.waitForTimeout(3000);
    if (ins?.repoType) {
      const shown = await page
        .getByText(ins.repoType, { exact: false })
        .first()
        .isVisible()
        .catch(() => false);
      console.log(
        `[VERIFY] repoType "${ins.repoType}": ${shown ? "MATCH" : "MISSING"}`
      );
    }
    if (ins?.architecturePattern) {
      const shown = await page
        .getByText(ins.architecturePattern, { exact: false })
        .first()
        .isVisible()
        .catch(() => false);
      console.log(
        `[VERIFY] architecturePattern "${ins.architecturePattern}": ${shown ? "MATCH" : "MISSING"}`
      );
    }
    await ss(page, "F-01-arch-verify");
  });

  test("F-02: Blueprint page renders", async ({ page, request }) => {
    const reposRes = await request.get(`${API_BASE}/repos`);
    const { items } = await reposRes.json();
    const r = items?.find((x: any) => x.status === "ready");
    if (!r) {
      test.skip();
      return;
    }
    await page.goto(`${BASE_URL}/repos/${r.id}/blueprint`, {
      waitUntil: "networkidle",
    });
    await page.waitForTimeout(3000);
    const content = await page.locator("body").textContent();
    console.log(
      `[VERIFY] Blueprint content length: ${content?.trim().length ?? 0}`
    );
    await ss(page, "F-02-blueprint");
  });
});

// ── G: NAVIGATION ────────────────────────────────────────────────────────────
test.describe("G: Navigation", () => {
  test.beforeEach(async ({ request }) => {
    const res = await request.get(`${API_BASE}/repos`);
    const { items } = await res.json();
    const r = items?.find((x: any) => x.status === "ready");
    if (r) {
      READY_ID = r.id;
    }
  });

  test("G-01: Clicking repo card navigates to overview", async ({ page }) => {
    if (!READY_ID) {
      test.skip();
      return;
    }
    await page.goto(BASE_URL, { waitUntil: "networkidle" });
    const card = page.locator(`a[href*="${READY_ID}"]`).first();
    await expect(card).toBeVisible();
    await card.click();
    await page.waitForURL(`**/repos/${READY_ID}`, { timeout: 10000 });
    console.log(`[PASS] Navigated to: ${page.url()}`);
    await ss(page, "G-01-nav-to-repo");
  });

  test("G-02: Browser back returns to landing", async ({ page }) => {
    if (!READY_ID) {
      test.skip();
      return;
    }
    await page.goto(BASE_URL, { waitUntil: "networkidle" });
    await page.goto(`${BASE_URL}/repos/${READY_ID}`, {
      waitUntil: "networkidle",
    });
    await page.goBack();
    await page
      .waitForURL(BASE_URL + "/", { timeout: 10000 })
      .catch(() => page.waitForURL(BASE_URL, { timeout: 5000 }));
    console.log(`[PASS] Back to: ${page.url()}`);
    await ss(page, "G-02-back-nav");
  });

  test("G-03: /ask page renders", async ({ page }) => {
    if (!READY_ID) {
      test.skip();
      return;
    }
    const res = await page.goto(`${BASE_URL}/repos/${READY_ID}/ask`, {
      waitUntil: "networkidle",
    });
    console.log(`[INFO] Ask status: ${res?.status()}`);
    await ss(page, "G-03-ask-page");
  });

  test("G-04: /graph page renders", async ({ page }) => {
    if (!READY_ID) {
      test.skip();
      return;
    }
    const res = await page.goto(`${BASE_URL}/repos/${READY_ID}/graph`, {
      waitUntil: "networkidle",
    });
    console.log(`[INFO] Graph status: ${res?.status()}`);
    await ss(page, "G-04-graph-page");
  });

  test("G-05: /files page renders", async ({ page }) => {
    if (!READY_ID) {
      test.skip();
      return;
    }
    const res = await page.goto(`${BASE_URL}/repos/${READY_ID}/files`, {
      waitUntil: "networkidle",
    });
    console.log(`[INFO] Files status: ${res?.status()}`);
    await ss(page, "G-05-files-page");
  });

  test("G-06: /search page renders", async ({ page }) => {
    if (!READY_ID) {
      test.skip();
      return;
    }
    const res = await page.goto(`${BASE_URL}/repos/${READY_ID}/search`, {
      waitUntil: "networkidle",
    });
    console.log(`[INFO] Search status: ${res?.status()}`);
    await ss(page, "G-06-search-page");
  });

  test("G-07: Direct URL navigation works", async ({ page }) => {
    if (!READY_ID) {
      test.skip();
      return;
    }
    const res = await page.goto(`${BASE_URL}/repos/${READY_ID}`, {
      waitUntil: "networkidle",
    });
    expect(res?.status()).toBe(200);
    const body = await page.locator("body").textContent();
    expect(body?.trim().length ?? 0).toBeGreaterThan(0);
    await ss(page, "G-07-direct-url");
  });

  test("G-08: Page refresh retains content", async ({ page }) => {
    if (!READY_ID) {
      test.skip();
      return;
    }
    await page.goto(`${BASE_URL}/repos/${READY_ID}`, {
      waitUntil: "networkidle",
    });
    await page.reload({ waitUntil: "networkidle" });
    const body = await page.locator("body").textContent();
    expect(body?.trim().length ?? 0).toBeGreaterThan(0);
    console.log("[PASS] Refresh retains content");
    await ss(page, "G-08-refresh");
  });

  test("G-09: Invalid repo ID shows error not blank", async ({ page }) => {
    const res = await page.goto(
      `${BASE_URL}/repos/00000000-0000-0000-0000-000000000000`,
      { waitUntil: "networkidle" }
    );
    const body = await page.locator("body").textContent();
    console.log(
      `[INFO] Invalid repo status: ${res?.status()}, content: ${body?.substring(0, 200)}`
    );
    expect(body?.trim().length ?? 0).toBeGreaterThan(0);
    await ss(page, "G-09-invalid-id");
  });
});

// ── H: GRAPH VISUALIZATION ───────────────────────────────────────────────────
test.describe("H: Graph Visualization", () => {
  test.beforeEach(async ({ request }) => {
    const res = await request.get(`${API_BASE}/repos`);
    const { items } = await res.json();
    const r = items?.find((x: any) => x.status === "ready");
    if (r) READY_ID = r.id;
  });

  test("H-01: Graph page loads without crash", async ({ page }) => {
    if (!READY_ID) {
      test.skip();
      return;
    }
    const errors: string[] = [];
    page.on("console", (m) => {
      if (m.type() === "error") errors.push(m.text());
    });
    await page.goto(`${BASE_URL}/repos/${READY_ID}/graph`, {
      waitUntil: "networkidle",
    });
    await page.waitForTimeout(3000);
    console.log(`[INFO] Graph console errors: ${errors.length}`);
    if (errors.length)
      console.log(`[ERRORS] ${JSON.stringify(errors.slice(0, 3))}`);
    await ss(page, "H-01-graph-page");
  });

  test("H-02: Graph API returns nodes and edges", async ({ request }) => {
    if (!READY_ID) {
      test.skip();
      return;
    }
    const res = await request.get(`${API_BASE}/repos/${READY_ID}/graph`);
    console.log(`[INFO] Graph API status: ${res.status()}`);
    if (res.ok()) {
      const data = await res.json();
      console.log(
        `[VERIFY] Nodes: ${data.nodes?.length ?? 0}, Edges: ${data.edges?.length ?? 0}`
      );
    } else {
      console.log(`[FAIL] Graph API ${res.status()}`);
    }
  });

  test("H-03: SVG or canvas present for graph render", async ({ page }) => {
    if (!READY_ID) {
      test.skip();
      return;
    }
    await page.goto(`${BASE_URL}/repos/${READY_ID}/graph`, {
      waitUntil: "networkidle",
    });
    await page.waitForTimeout(5000);
    const svgs = await page.locator("svg").count();
    const canvases = await page.locator("canvas").count();
    console.log(`[INFO] SVG: ${svgs}, Canvas: ${canvases}`);
    if (svgs === 0 && canvases === 0)
      console.log("[FAIL] No visualization elements (SVG/canvas)");
    else console.log("[PASS] Visualization elements present");
    await ss(page, "H-03-graph-render");
  });
});

// ── I: ASK REPO ─────────────────────────────────────────────────────────────
test.describe("I: Ask Repo", () => {
  test.beforeEach(async ({ request }) => {
    const res = await request.get(`${API_BASE}/repos`);
    const { items } = await res.json();
    const r = items?.find((x: any) => x.status === "ready");
    if (r) {
      READY_ID = r.id;
      READY_NAME = r.name;
    }
  });

  test("I-01: Ask Repo interface renders with input, button, suggestions", async ({
    page,
  }) => {
    if (!READY_ID) {
      test.skip();
      return;
    }
    await page.goto(`${BASE_URL}/repos/${READY_ID}/ask`, {
      waitUntil: "networkidle",
    });
    const textarea = page
      .locator("textarea[data-testid='ask-repo-input']")
      .first();
    const inputVisible = await textarea.isVisible().catch(() => false);
    console.log(`[VERIFY] Ask input visible: ${inputVisible}`);
    const btn = page.locator("[data-testid='ask-repo-submit']").first();
    const btnVisible = await btn.isVisible().catch(() => false);
    console.log(`[VERIFY] Submit button visible: ${btnVisible}`);
    const chips = page.locator("[id^='ask-suggestion-']");
    console.log(`[VERIFY] Suggestion chips: ${await chips.count()}`);
    await ss(page, "I-01-ask-interface");
  });

  test("I-02: Ask 'What type of system is this?' — verify response", async ({
    page,
  }) => {
    if (!READY_ID) {
      test.skip();
      return;
    }
    let apiResp: any = null;
    let apiReq: any = null;
    page.on("request", (req) => {
      if (req.url().includes("/ask") && req.method() === "POST")
        apiReq = { url: req.url(), body: req.postDataJSON() };
    });
    page.on("response", async (res) => {
      if (res.url().includes("/ask") && res.request().method() === "POST")
        try {
          apiResp = await res.json();
        } catch {}
    });
    await page.goto(`${BASE_URL}/repos/${READY_ID}/ask`, {
      waitUntil: "networkidle",
    });
    const textarea = page
      .locator("textarea[data-testid='ask-repo-input']")
      .first();
    if (!(await textarea.isVisible())) {
      console.log("[BLOCKED] No textarea");
      return;
    }
    await textarea.fill("What type of system is this?");
    await page.keyboard.press("Enter");
    const responseEl = page
      .locator("[data-testid='ask-repo-response']")
      .first();
    await responseEl.waitFor({ timeout: 90000 });
    const answer = await responseEl.textContent();
    console.log(`[VERIFY] Answer (300 chars): ${answer?.substring(0, 300)}`);
    expect(answer?.trim().length ?? 0).toBeGreaterThan(0);
    expect(answer).not.toContain("Something went wrong");
    if (apiReq)
      console.log(
        `[VERIFY] Request URL correct repo: ${apiReq.url.includes(READY_ID)}`
      );
    if (apiResp) {
      console.log(
        `[VERIFY] mode=${apiResp.mode}, confidence=${apiResp.confidence_label}, gen_src=${apiResp.generation_source}`
      );
      console.log(
        `[VERIFY] citations=${apiResp.citations?.length ?? 0}, answer_len=${apiResp.answer?.length ?? 0}`
      );
      if ((apiResp.citations?.length ?? 0) === 0)
        console.log("[WARN] EVIDENCE MISSING — no citations");
    }
    await ss(page, "I-02-ask-response");
  });

  test("I-03: Ask about technology stack — verify evidence", async ({
    page,
  }) => {
    if (!READY_ID) {
      test.skip();
      return;
    }
    let apiResp: any = null;
    page.on("response", async (res) => {
      if (res.url().includes("/ask") && res.request().method() === "POST")
        try {
          apiResp = await res.json();
        } catch {}
    });
    await page.goto(`${BASE_URL}/repos/${READY_ID}/ask`, {
      waitUntil: "networkidle",
    });
    const textarea = page
      .locator("textarea[data-testid='ask-repo-input']")
      .first();
    if (!(await textarea.isVisible())) {
      return;
    }
    await textarea.fill("What technologies does this repository use?");
    await page.keyboard.press("Enter");
    const responseEl = page
      .locator("[data-testid='ask-repo-response']")
      .first();
    await responseEl.waitFor({ timeout: 90000 });
    const answer = await responseEl.textContent();
    console.log(`[VERIFY] Answer: ${answer?.substring(0, 300)}`);
    if (apiResp?.citations?.length === 0)
      console.log("[FAIL] EVIDENCE MISSING — citations empty");
    else if (apiResp?.citations)
      console.log(`[PASS] Citations: ${apiResp.citations.length}`);
    await ss(page, "I-03-tech-stack");
  });

  test("I-04: Suggestion chip triggers question and response", async ({
    page,
  }) => {
    if (!READY_ID) {
      test.skip();
      return;
    }
    await page.goto(`${BASE_URL}/repos/${READY_ID}/ask`, {
      waitUntil: "networkidle",
    });
    const chip = page.locator("[id^='ask-suggestion-']").first();
    if (!(await chip.isVisible())) {
      console.log("[BLOCKED] No chips");
      return;
    }
    console.log(`[INFO] Clicking chip: "${await chip.textContent()}"`);
    await chip.click();
    const responseEl = page
      .locator("[data-testid='ask-repo-response']")
      .first();
    await responseEl.waitFor({ timeout: 90000 });
    const answer = await responseEl.textContent();
    expect(answer?.trim().length ?? 0).toBeGreaterThan(0);
    console.log(`[PASS] Chip answer length: ${answer?.length}`);
    await ss(page, "I-04-chip");
  });

  test("I-05: Loading spinner appears and disappears", async ({ page }) => {
    if (!READY_ID) {
      test.skip();
      return;
    }
    await page.goto(`${BASE_URL}/repos/${READY_ID}/ask`, {
      waitUntil: "networkidle",
    });
    const textarea = page
      .locator("textarea[data-testid='ask-repo-input']")
      .first();
    if (!(await textarea.isVisible())) {
      return;
    }
    await textarea.fill("How is this repository structured?");
    await page.locator("[data-testid='ask-repo-submit']").click();
    const spinner = page.locator(".animate-spin");
    const hadSpinner = await spinner.isVisible().catch(() => false);
    console.log(`[VERIFY] Spinner appeared: ${hadSpinner}`);
    await page
      .locator("[data-testid='ask-repo-response']")
      .first()
      .waitFor({ timeout: 90000 });
    const spinnerGone = !(await spinner.isVisible().catch(() => false));
    console.log(`[VERIFY] Spinner gone after response: ${spinnerGone}`);
    await ss(page, "I-05-loading");
  });

  test("I-06: Evidence panel expands and shows source links", async ({
    page,
  }) => {
    if (!READY_ID) {
      test.skip();
      return;
    }
    let apiResp: any = null;
    page.on("response", async (res) => {
      if (res.url().includes("/ask") && res.request().method() === "POST")
        try {
          apiResp = await res.json();
        } catch {}
    });
    await page.goto(`${BASE_URL}/repos/${READY_ID}/ask`, {
      waitUntil: "networkidle",
    });
    const textarea = page
      .locator("textarea[data-testid='ask-repo-input']")
      .first();
    if (!(await textarea.isVisible())) {
      return;
    }
    await textarea.fill("Which database is used?");
    await page.keyboard.press("Enter");
    await page
      .locator("[data-testid='ask-repo-response']")
      .first()
      .waitFor({ timeout: 90000 });
    const evBtn = page.locator("[aria-expanded='false']").first();
    if (await evBtn.isVisible().catch(() => false)) {
      await evBtn.click();
      await page.waitForTimeout(500);
      const sources = page.locator("a[href*='/files']");
      const cnt = await sources.count();
      console.log(`[VERIFY] Source links after expand: ${cnt}`);
      if (cnt === 0 && (apiResp?.citations?.length ?? 0) > 0)
        console.log("[FAIL] API has citations but UI shows no source links");
      else if (cnt > 0) console.log(`[PASS] Evidence links shown: ${cnt}`);
    } else {
      console.log("[INFO] No expandable evidence panel");
    }
    await ss(page, "I-06-evidence");
  });

  test("I-07: Ask API — 'How does the main API work?'", async ({ page }) => {
    if (!READY_ID) {
      test.skip();
      return;
    }
    let apiResp: any = null;
    page.on("response", async (res) => {
      if (res.url().includes("/ask") && res.request().method() === "POST")
        try {
          apiResp = await res.json();
        } catch {}
    });
    await page.goto(`${BASE_URL}/repos/${READY_ID}/ask`, {
      waitUntil: "networkidle",
    });
    const textarea = page
      .locator("textarea[data-testid='ask-repo-input']")
      .first();
    if (!(await textarea.isVisible())) {
      return;
    }
    await textarea.fill("How does the main API work?");
    await page.keyboard.press("Enter");
    await page
      .locator("[data-testid='ask-repo-response']")
      .first()
      .waitFor({ timeout: 90000 });
    const answer = await page
      .locator("[data-testid='ask-repo-response']")
      .first()
      .textContent();
    console.log(`[VERIFY] API answer: ${answer?.substring(0, 300)}`);
    if (apiResp) {
      console.log(
        `[VERIFY] mode=${apiResp.mode}, provider=${apiResp.provider}, model=${apiResp.llm_model}`
      );
    }
    await ss(page, "I-07-main-api-question");
  });
});

// ── J: FOLLOW-UP CONVERSATION ────────────────────────────────────────────────
test.describe("J: Follow-up Conversation", () => {
  test.beforeEach(async ({ request }) => {
    const res = await request.get(`${API_BASE}/repos`);
    const { items } = await res.json();
    const r = items?.find((x: any) => x.status === "ready");
    if (r) READY_ID = r.id;
  });

  test("J-01: 3-turn conversation — context maintained", async ({ page }) => {
    if (!READY_ID) {
      test.skip();
      return;
    }
    const reqs: any[] = [];
    page.on("request", (req) => {
      if (req.url().includes("/ask") && req.method() === "POST")
        reqs.push({ url: req.url(), body: req.postDataJSON() });
    });
    await page.goto(`${BASE_URL}/repos/${READY_ID}/ask`, {
      waitUntil: "networkidle",
    });
    const textarea = page
      .locator("textarea[data-testid='ask-repo-input']")
      .first();
    if (!(await textarea.isVisible())) {
      test.skip();
      return;
    }

    await textarea.fill("What does this repository do?");
    await page.keyboard.press("Enter");
    await page
      .locator("[data-testid='ask-repo-response']")
      .nth(0)
      .waitFor({ timeout: 90000 });
    await ss(page, "J-01a");

    await textarea.fill("What are the main modules?");
    await page.keyboard.press("Enter");
    await page
      .locator("[data-testid='ask-repo-response']")
      .nth(1)
      .waitFor({ timeout: 90000 });
    await ss(page, "J-01b");

    await textarea.fill("Where is the entry point?");
    await page.keyboard.press("Enter");
    await page
      .locator("[data-testid='ask-repo-response']")
      .nth(2)
      .waitFor({ timeout: 90000 });
    await ss(page, "J-01c");

    const count = await page
      .locator("[data-testid='ask-repo-response']")
      .count();
    expect(count).toBe(3);
    console.log(`[VERIFY] Responses in thread: ${count}`);
    for (const r of reqs) {
      console.log(
        `[VERIFY] Req uses correct repo: ${r.url.includes(READY_ID)}`
      );
    }
  });

  test("J-02: Repo switch clears conversation", async ({ page, request }) => {
    const res = await request.get(`${API_BASE}/repos`);
    const { items } = await res.json();
    const ready = items?.filter((x: any) => x.status === "ready") ?? [];
    if (ready.length < 2) {
      console.log("[BLOCKED] Need 2+ ready repos");
      return;
    }
    await page.goto(`${BASE_URL}/repos/${ready[0].id}/ask`, {
      waitUntil: "networkidle",
    });
    const textarea = page
      .locator("textarea[data-testid='ask-repo-input']")
      .first();
    if (!(await textarea.isVisible())) {
      return;
    }
    await textarea.fill("What is this repo?");
    await page.keyboard.press("Enter");
    await page
      .locator("[data-testid='ask-repo-response']")
      .first()
      .waitFor({ timeout: 90000 });
    await page.goto(`${BASE_URL}/repos/${ready[1].id}/ask`, {
      waitUntil: "networkidle",
    });
    const leftover = await page
      .locator("[data-testid='ask-repo-response']")
      .count();
    console.log(
      `[VERIFY] Leftover responses after repo switch: ${leftover} (expect 0)`
    );
    if (leftover > 0)
      console.log("[FAIL] Context leak — conversation not cleared");
    else console.log("[PASS] Conversation cleared on repo switch");
    await ss(page, "J-02-context-reset");
  });
});

// ── K: SEARCH & API EXPLORER ─────────────────────────────────────────────────
test.describe("K: Search & API Explorer", () => {
  test.beforeEach(async ({ request }) => {
    const res = await request.get(`${API_BASE}/repos`);
    const { items } = await res.json();
    const r = items?.find((x: any) => x.status === "ready");
    if (r) READY_ID = r.id;
  });

  test("K-01: Search page renders with input", async ({ page }) => {
    if (!READY_ID) {
      test.skip();
      return;
    }
    await page.goto(`${BASE_URL}/repos/${READY_ID}/search`, {
      waitUntil: "networkidle",
    });
    const input = page.locator("input").first();
    const visible = await input.isVisible().catch(() => false);
    console.log(`[VERIFY] Search input visible: ${visible}`);
    await ss(page, "K-01-search");
  });

  test("K-02: Semantic search API responds", async ({ request }) => {
    if (!READY_ID) {
      test.skip();
      return;
    }
    const res = await request.post(`${API_BASE}/repos/${READY_ID}/search`, {
      data: { query: "main function", top_k: 5 },
    });
    console.log(`[INFO] Search API status: ${res.status()}`);
    if (res.ok()) {
      const data = await res.json();
      console.log(
        `[VERIFY] Results: ${(data.results || data.items || []).length}`
      );
    } else {
      console.log(`[FAIL] Search API ${res.status()}`);
    }
  });

  test("K-03: Blueprint page renders", async ({ page }) => {
    if (!READY_ID) {
      test.skip();
      return;
    }
    await page.goto(`${BASE_URL}/repos/${READY_ID}/blueprint`, {
      waitUntil: "networkidle",
    });
    await page.waitForTimeout(3000);
    const content = await page.locator("body").textContent();
    console.log(
      `[VERIFY] Blueprint content: ${content?.trim().length ?? 0} chars`
    );
    await ss(page, "K-03-blueprint");
  });
});

// ── L: LOADING STATES ────────────────────────────────────────────────────────
test.describe("L: Loading States", () => {
  test("L-01: Indexing repo shows progress indicators", async ({
    page,
    request,
  }) => {
    const res = await request.get(`${API_BASE}/repos`);
    const { items } = await res.json();
    const r = items?.find(
      (x: any) => !["ready", "failed", "error"].includes(x.status)
    );
    if (!r) {
      console.log("[BLOCKED] No indexing repo");
      return;
    }
    await page.goto(`${BASE_URL}/repos/${r.id}`, { waitUntil: "networkidle" });
    await page.waitForTimeout(2000);
    const loaders = page.locator(
      ".animate-pulse, .animate-spin, [class*='skeleton']"
    );
    const cnt = await loaders.count();
    console.log(`[VERIFY] Progress indicators: ${cnt}`);
    await ss(page, "L-01-indexing-state");
  });

  test("L-02: Ask input disabled during AI processing", async ({
    page,
    request,
  }) => {
    const res = await request.get(`${API_BASE}/repos`);
    const { items } = await res.json();
    const r = items?.find((x: any) => x.status === "ready");
    if (!r) {
      test.skip();
      return;
    }
    await page.goto(`${BASE_URL}/repos/${r.id}/ask`, {
      waitUntil: "networkidle",
    });
    const textarea = page
      .locator("textarea[data-testid='ask-repo-input']")
      .first();
    if (!(await textarea.isVisible())) {
      return;
    }
    await textarea.fill("Test loading state");
    await page.locator("[data-testid='ask-repo-submit']").click();
    const disabled = await textarea.isDisabled().catch(() => false);
    console.log(`[VERIFY] Textarea disabled during processing: ${disabled}`);
    await page
      .locator("[data-testid='ask-repo-response']")
      .first()
      .waitFor({ timeout: 90000 });
    await ss(page, "L-02-loading");
  });
});

// ── M: ERROR STATES ──────────────────────────────────────────────────────────
test.describe("M: Error States", () => {
  test("M-01: Failed repo shows error/recovery UI", async ({
    page,
    request,
  }) => {
    const res = await request.get(`${API_BASE}/repos`);
    const { items } = await res.json();
    const r = items?.find((x: any) => x.status === "failed");
    if (!r) {
      console.log("[BLOCKED] No failed repo");
      return;
    }
    await page.goto(`${BASE_URL}/repos/${r.id}`, { waitUntil: "networkidle" });
    await page.waitForTimeout(2000);
    const body = await page.locator("body").textContent();
    const hasError =
      body?.toLowerCase().includes("fail") ||
      body?.toLowerCase().includes("error");
    console.log(`[VERIFY] Error text present for failed repo: ${hasError}`);
    await ss(page, "M-01-failed-repo");
  });

  test("M-02: API 500 on Ask shows graceful error message", async ({
    page,
    request,
  }) => {
    const res = await request.get(`${API_BASE}/repos`);
    const { items } = await res.json();
    const r = items?.find((x: any) => x.status === "ready");
    if (!r) {
      test.skip();
      return;
    }
    await page.route(`**/api/v1/repos/${r.id}/ask-v2`, (route) =>
      route.fulfill({ status: 500, body: '{"detail":"Internal Server Error"}' })
    );
    await page.goto(`${BASE_URL}/repos/${r.id}/ask`, {
      waitUntil: "networkidle",
    });
    const textarea = page
      .locator("textarea[data-testid='ask-repo-input']")
      .first();
    if (!(await textarea.isVisible())) {
      return;
    }
    await textarea.fill("Test 500 handling");
    await page.keyboard.press("Enter");
    const responseEl = page
      .locator("[data-testid='ask-repo-response']")
      .first();
    await responseEl.waitFor({ timeout: 15000 });
    const answer = await responseEl.textContent();
    console.log(`[VERIFY] Error message: "${answer}"`);
    const graceful =
      answer?.toLowerCase().includes("error") ||
      answer?.toLowerCase().includes("try again");
    console.log(`[VERIFY] Graceful error shown: ${graceful}`);
    await ss(page, "M-02-error-500");
  });

  test("M-03: Network abort shows graceful error", async ({
    page,
    request,
  }) => {
    const res = await request.get(`${API_BASE}/repos`);
    const { items } = await res.json();
    const r = items?.find((x: any) => x.status === "ready");
    if (!r) {
      test.skip();
      return;
    }
    await page.route(`**/api/v1/repos/${r.id}/ask-v2`, (route) =>
      route.abort("failed")
    );
    await page.goto(`${BASE_URL}/repos/${r.id}/ask`, {
      waitUntil: "networkidle",
    });
    const textarea = page
      .locator("textarea[data-testid='ask-repo-input']")
      .first();
    if (!(await textarea.isVisible())) {
      return;
    }
    await textarea.fill("Test abort handling");
    await page.keyboard.press("Enter");
    const responseEl = page
      .locator("[data-testid='ask-repo-response']")
      .first();
    await responseEl.waitFor({ timeout: 15000 });
    const answer = await responseEl.textContent();
    console.log(`[VERIFY] Abort error shown: "${answer}"`);
    await ss(page, "M-03-network-abort");
  });
});

// ── N: RESPONSIVE TESTING ────────────────────────────────────────────────────
test.describe("N: Responsive Testing", () => {
  const VIEWPORTS = [
    { name: "desktop", w: 1440, h: 900 },
    { name: "laptop", w: 1280, h: 800 },
    { name: "tablet", w: 768, h: 1024 },
    { name: "mobile", w: 390, h: 844 },
  ];
  for (const vp of VIEWPORTS) {
    test(`N-01: Landing at ${vp.name} (${vp.w}x${vp.h})`, async ({ page }) => {
      await page.setViewportSize({ width: vp.w, height: vp.h });
      await page.goto(BASE_URL, { waitUntil: "networkidle" });
      const overflow = await page.evaluate(
        () => document.body.scrollWidth > window.innerWidth + 5
      );
      if (overflow) console.log(`[FAIL] Horizontal overflow at ${vp.name}`);
      else console.log(`[PASS] No overflow at ${vp.name}`);
      const h1 = await page
        .locator("h1")
        .first()
        .isVisible()
        .catch(() => false);
      console.log(`[VERIFY] H1 visible at ${vp.name}: ${h1}`);
      await ss(page, `N-01-${vp.name}`);
    });
  }
});

// ── O: ACCESSIBILITY ─────────────────────────────────────────────────────────
test.describe("O: Accessibility", () => {
  test("O-01: Input elements have labels/placeholders/aria", async ({
    page,
  }) => {
    await page.goto(BASE_URL, { waitUntil: "networkidle" });
    const inputs = await page.locator("input, textarea").all();
    const issues: string[] = [];
    for (const inp of inputs) {
      const id = await inp.getAttribute("id");
      const aria = await inp.getAttribute("aria-label");
      const ph = await inp.getAttribute("placeholder");
      const hasLabel = id
        ? (await page.locator(`label[for="${id}"]`).count()) > 0
        : false;
      if (!hasLabel && !aria && !ph)
        issues.push(`${await inp.evaluate((e) => e.tagName)} missing label`);
    }
    console.log(`[VERIFY] Inputs without labels: ${issues.length}`);
    if (issues.length) console.log(`[FAIL] ${JSON.stringify(issues)}`);
    await ss(page, "O-01-labels");
  });

  test("O-02: Buttons have accessible names", async ({ page }) => {
    await page.goto(BASE_URL, { waitUntil: "networkidle" });
    const buttons = await page.locator("button").all();
    const issues: string[] = [];
    for (const btn of buttons) {
      const text = await btn.textContent();
      const aria = await btn.getAttribute("aria-label");
      const ariaLB = await btn.getAttribute("aria-labelledby");
      if (!text?.trim() && !aria && !ariaLB) {
        const id = await btn.getAttribute("id");
        issues.push(`button id="${id}" has no accessible name`);
      }
    }
    console.log(`[VERIFY] Buttons without names: ${issues.length}`);
    if (issues.length)
      console.log(`[WARN] ${JSON.stringify(issues.slice(0, 10))}`);
    await ss(page, "O-02-buttons");
  });

  test("O-03: Keyboard navigation — focus travels", async ({ page }) => {
    await page.goto(BASE_URL, { waitUntil: "networkidle" });
    await page.keyboard.press("Tab");
    const el1 = await page.evaluate(
      () => document.activeElement?.tagName ?? "none"
    );
    await page.keyboard.press("Tab");
    const el2 = await page.evaluate(
      () => document.activeElement?.tagName ?? "none"
    );
    console.log(`[INFO] Tab targets: ${el1}, ${el2}`);
    await ss(page, "O-03-keyboard");
  });
});

// ── P: BROWSER CONSOLE AUDIT ─────────────────────────────────────────────────
test.describe("P: Browser Console", () => {
  test("P-01: Landing page console errors", async ({ page }) => {
    const errors: string[] = [],
      warnings: string[] = [];
    page.on("console", (m) => {
      if (m.type() === "error") errors.push(m.text());
      if (m.type() === "warning") warnings.push(m.text());
    });
    page.on("pageerror", (e) => errors.push(`[PAGE ERROR] ${e.message}`));
    await page.goto(BASE_URL, { waitUntil: "networkidle" });
    await page.waitForTimeout(2000);
    console.log(
      `[METRIC] Errors: ${errors.length}, Warnings: ${warnings.length}`
    );
    const critical = errors.filter(
      (e) => !e.includes("favicon") && !e.includes("DevTools")
    );
    if (critical.length)
      console.log(`[FAIL] Critical: ${JSON.stringify(critical.slice(0, 5))}`);
    fs.writeFileSync(
      path.join(LOG_DIR, "landing-console.json"),
      JSON.stringify({ errors, warnings }, null, 2)
    );
  });

  test("P-02: Overview page console errors", async ({ page, request }) => {
    const res = await request.get(`${API_BASE}/repos`);
    const { items } = await res.json();
    const r = items?.find((x: any) => x.status === "ready");
    if (!r) {
      test.skip();
      return;
    }
    const errors: string[] = [],
      warnings: string[] = [];
    page.on("console", (m) => {
      if (m.type() === "error") errors.push(m.text());
      if (m.type() === "warning") warnings.push(m.text());
    });
    page.on("pageerror", (e) => errors.push(`[PAGE ERROR] ${e.message}`));
    await page.goto(`${BASE_URL}/repos/${r.id}`, { waitUntil: "networkidle" });
    await page.waitForTimeout(3000);
    console.log(
      `[METRIC] Overview errors: ${errors.length}, warnings: ${warnings.length}`
    );
    if (errors.length)
      console.log(`[FAIL] ${JSON.stringify(errors.slice(0, 5))}`);
    fs.writeFileSync(
      path.join(LOG_DIR, "overview-console.json"),
      JSON.stringify({ errors, warnings }, null, 2)
    );
  });
});

// ── Q: NETWORK VALIDATION ────────────────────────────────────────────────────
test.describe("Q: Network Validation", () => {
  test("Q-01: Landing page API calls — all 2xx", async ({ page }) => {
    const log: any[] = [];
    page.on("response", (res) => {
      if (res.url().includes("/api/"))
        log.push({
          method: res.request().method(),
          url: res.url(),
          status: res.status(),
        });
    });
    await page.goto(BASE_URL, { waitUntil: "networkidle" });
    await page.waitForTimeout(2000);
    console.log(`[INFO] API calls on landing: ${log.length}`);
    const failed = log.filter((r) => r.status >= 400);
    if (failed.length)
      console.log(`[FAIL] Failed requests: ${JSON.stringify(failed)}`);
    else console.log("[PASS] All API calls 2xx");
    fs.writeFileSync(
      path.join(LOG_DIR, "landing-network.json"),
      JSON.stringify(log, null, 2)
    );
  });

  test("Q-02: Overview API requests use correct repo ID", async ({
    page,
    request,
  }) => {
    const res = await request.get(`${API_BASE}/repos`);
    const { items } = await res.json();
    const r = items?.find((x: any) => x.status === "ready");
    if (!r) {
      test.skip();
      return;
    }
    const log: any[] = [];
    page.on("response", (resp) => {
      if (resp.url().includes("/api/"))
        log.push({
          method: resp.request().method(),
          url: resp.url(),
          status: resp.status(),
        });
    });
    await page.goto(`${BASE_URL}/repos/${r.id}`, { waitUntil: "networkidle" });
    await page.waitForTimeout(3000);
    for (const req of log) {
      if (req.url.includes("/repos/") && req.url.includes("/api/v1/")) {
        const correct = req.url.includes(r.id);
        if (!correct)
          console.log(`[FAIL] Wrong repo ID in request: ${req.url}`);
      }
    }
    const failed = log.filter((x) => x.status >= 400);
    if (failed.length)
      console.log(`[FAIL] Failed API reqs: ${JSON.stringify(failed)}`);
    fs.writeFileSync(
      path.join(LOG_DIR, "overview-network.json"),
      JSON.stringify(log, null, 2)
    );
  });

  test("Q-03: No excessive duplicate API requests", async ({
    page,
    request,
  }) => {
    const res = await request.get(`${API_BASE}/repos`);
    const { items } = await res.json();
    const r = items?.find((x: any) => x.status === "ready");
    if (!r) {
      test.skip();
      return;
    }
    const counts: Record<string, number> = {};
    page.on("request", (req) => {
      const k = `${req.method()}:${req.url().split("?")[0]}`;
      counts[k] = (counts[k] || 0) + 1;
    });
    await page.goto(`${BASE_URL}/repos/${r.id}`, { waitUntil: "networkidle" });
    await page.waitForTimeout(5000);
    const excess = Object.entries(counts)
      .filter(([, n]) => n > 3)
      .map(([u, n]) => ({ url: u, count: n }));
    if (excess.length)
      console.log(`[WARN] Excessive requests: ${JSON.stringify(excess)}`);
    else console.log("[PASS] No excessive duplicate requests");
  });
});

// ── R: PERFORMANCE ───────────────────────────────────────────────────────────
test.describe("R: Performance", () => {
  test("R-01: Page load timing metrics", async ({ page }) => {
    await page.goto(BASE_URL, { waitUntil: "networkidle" });
    const m = await page.evaluate(() => {
      const nav = performance.getEntriesByType(
        "navigation"
      )[0] as PerformanceNavigationTiming;
      return {
        dcl: Math.round(nav.domContentLoadedEventEnd - nav.startTime),
        load: Math.round(nav.loadEventEnd - nav.startTime),
        ttfb: Math.round(nav.responseStart - nav.startTime),
        interactive: Math.round(nav.domInteractive - nav.startTime),
      };
    });
    console.log(
      `[METRIC] TTFB=${m.ttfb}ms, DCL=${m.dcl}ms, Load=${m.load}ms, Interactive=${m.interactive}ms`
    );
    if (m.load > 5000) console.log("[WARN] Load > 5s — performance issue");
  });
});

// ── S: FILES PAGE ────────────────────────────────────────────────────────────
test.describe("S: Files Page", () => {
  test.beforeEach(async ({ request }) => {
    const res = await request.get(`${API_BASE}/repos`);
    const { items } = await res.json();
    const r = items?.find((x: any) => x.status === "ready");
    if (r) READY_ID = r.id;
  });

  test("S-01: Files page renders", async ({ page }) => {
    if (!READY_ID) {
      test.skip();
      return;
    }
    await page.goto(`${BASE_URL}/repos/${READY_ID}/files`, {
      waitUntil: "networkidle",
    });
    await page.waitForTimeout(2000);
    const body = await page.locator("body").textContent();
    console.log(`[VERIFY] Files content: ${body?.trim().length ?? 0} chars`);
    await ss(page, "S-01-files");
  });

  test("S-02: Files API returns file list", async ({ request }) => {
    if (!READY_ID) {
      test.skip();
      return;
    }
    const res = await request.get(`${API_BASE}/repos/${READY_ID}/files`);
    console.log(`[INFO] Files API status: ${res.status()}`);
    if (res.ok()) {
      const data = await res.json();
      console.log(`[VERIFY] Files: ${(data.files || data.items || []).length}`);
    }
  });
});

// ── V: DATA ACCURACY SPOT CHECK ──────────────────────────────────────────────
test.describe("V: Data Accuracy — API vs UI", () => {
  test("V-01: total_files count shows on overview", async ({
    page,
    request,
  }) => {
    const res = await request.get(`${API_BASE}/repos`);
    const { items } = await res.json();
    const r = items?.find(
      (x: any) => x.status === "ready" && x.total_files > 0
    );
    if (!r) {
      test.skip();
      return;
    }
    console.log(`[BACKEND] total_files (repos API): ${r.total_files}`);
    const insRes = await request.get(
      `${API_BASE}/repos/${r.id}/overview-insights`
    );
    const ins = insRes.ok() ? await insRes.json() : null;
    console.log(`[BACKEND] totalFiles (insights API): ${ins?.totalFiles}`);
    await page.goto(`${BASE_URL}/repos/${r.id}`, { waitUntil: "networkidle" });
    await page.waitForTimeout(3000);
    const pageText = await page.locator("body").textContent();
    const showsApi = pageText?.includes(r.total_files.toString());
    const showsIns = ins?.totalFiles
      ? pageText?.includes(ins.totalFiles.toString())
      : false;
    console.log(
      `[VERIFY] repos.total_files shown: ${showsApi ? "MATCH" : "MISSING"}`
    );
    console.log(
      `[VERIFY] insights.totalFiles shown: ${showsIns ? "MATCH" : "MISSING"}`
    );
    if (!showsApi && !showsIns)
      console.log("[FAIL] File count not shown in UI");
    await ss(page, "V-01-file-count");
  });

  test("V-02: Primary language shown on overview", async ({
    page,
    request,
  }) => {
    const res = await request.get(`${API_BASE}/repos`);
    const { items } = await res.json();
    const r = items?.find(
      (x: any) => x.status === "ready" && x.primary_language
    );
    if (!r) {
      test.skip();
      return;
    }
    console.log(`[BACKEND] primary_language: ${r.primary_language}`);
    await page.goto(`${BASE_URL}/repos/${r.id}`, { waitUntil: "networkidle" });
    await page.waitForTimeout(3000);
    const pageText = await page.locator("body").textContent();
    const shown = pageText?.includes(r.primary_language);
    console.log(
      `[VERIFY] Language "${r.primary_language}": ${shown ? "MATCH" : "MISSING"}`
    );
    if (!shown)
      console.log("[FAIL] Primary language not shown — data mapping issue");
    await ss(page, "V-02-language");
  });

  test("V-03: Status badges on landing match API", async ({
    page,
    request,
  }) => {
    const res = await request.get(`${API_BASE}/repos`);
    const { items } = await res.json();
    await page.goto(BASE_URL, { waitUntil: "networkidle" });
    await page.waitForTimeout(2000);
    let mismatches = 0;
    for (const r of (items ?? []).slice(0, 5)) {
      const card = page.locator(`a[href*="${r.id}"]`).first();
      if (!(await card.isVisible().catch(() => false))) continue;
      const text = (await card.textContent())?.toLowerCase() ?? "";
      const match = text.includes(r.status.toLowerCase());
      console.log(
        `[VERIFY] Repo "${r.name}" status "${r.status}": ${match ? "MATCH" : "MISMATCH"}`
      );
      if (!match) mismatches++;
    }
    if (mismatches) console.log(`[FAIL] ${mismatches} status mismatches`);
    else console.log("[PASS] All status badges correct");
    await ss(page, "V-03-status-badges");
  });
});
