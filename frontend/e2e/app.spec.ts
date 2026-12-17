/**
 * End-to-end tests against the real backend and a freshly seeded SYNTHETIC demo database (scripts/e2e_backend.sh).
 * No API mocking: every assertion is backed by real backend responses.
 */
import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

const ADMIN = { email: "admin@example.com", password: "E2e-Synthetic-Passw0rd!" };
const VIEWER = { email: "viewer@example.com", password: "E2e-Synthetic-Passw0rd!" };
const API = `http://127.0.0.1:${process.env.E2E_BACKEND_PORT ?? 8010}/api/v1`;

const pageErrors: string[] = [];
test.beforeEach(({ page }) => {
  pageErrors.length = 0;
  page.on("pageerror", (e) => pageErrors.push(e.message));
});
test.afterEach(() => {
  expect(pageErrors, "uncaught browser errors").toEqual([]);
});

async function login(page: Page, who = ADMIN) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(who.email);
  await page.getByLabel("Password").fill(who.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("navigation", { name: "Primary" })).toBeVisible();
}

async function token(request: APIRequestContext, who = ADMIN) {
  const r = await request.post(`${API}/auth/login`, { data: who });
  return (await r.json()).access_token as string;
}

async function demoAccount(request: APIRequestContext, t: string) {
  const accts = await (await request.get(`${API}/accounts`, { headers: { Authorization: `Bearer ${t}` } })).json();
  return accts.find((a: any) => a.name.includes("SYNTHETIC DEMO"));
}

test("login rejects bad credentials and shows an error", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Email").fill(ADMIN.email);
  await page.getByLabel("Password").fill("wrong-password-123");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("alert")).toBeVisible();
  await expect(page).toHaveURL(/\/login/);
});

test("unauthenticated access redirects to login", async ({ page }) => {
  await page.goto("/heatmap");
  await expect(page).toHaveURL(/\/login/);
});

test("executive dashboard shows backend-computed pipeline, unknown revenue and the synthetic label", async ({ page, request }) => {
  const t = await token(request);
  const acct = await demoAccount(request, t);
  const summary = await (await request.get(`${API}/accounts/${acct.id}/pipeline/summary`, { headers: { Authorization: `Bearer ${t}` } })).json();
  await login(page);
  await expect(page.getByRole("heading", { name: acct.name })).toBeVisible();
  await expect(page.getByText("SYNTHETIC DATA")).toBeVisible();
  const q = page.getByRole("button", { name: /Qualified pipeline \(CRM\)/ });
  await expect(q).toContainText(`${summary.qualified.opportunity_count} distinct opportunities`);
  // Missing revenue is unknown, never zero.
  await expect(page.getByRole("button", { name: /Verified TCS revenue/ })).toContainText("Unknown");
  await expect(page.getByRole("button", { name: /Verified TCS revenue/ })).toContainText("unknown, not zero");
  // Hypotheses are labeled separately from pipeline.
  await expect(page.getByRole("button", { name: /AI hypotheses \(not pipeline\)/ })).toBeVisible();
  await expect(page.getByText("Top pursuit candidates")).toBeVisible();
});

test("heatmap renders BU rows, labels non-additive cells and opens a cell drawer with CRM records", async ({ page }) => {
  await login(page);
  await page.getByRole("link", { name: "BU × Practice Heatmap" }).click();
  await expect(page.getByRole("rowheader", { name: /Claims & Payment Integrity/ })).toBeVisible();
  await expect(page.getByText(/Non-additive/)).toBeVisible();
  const cell = page.getByRole("button", { name: /Claims & Payment Integrity × .*: .*·/ }).first();
  await cell.click();
  const drawer = page.getByRole("dialog");
  await expect(drawer.getByText("CRM records in this cell")).toBeVisible();
  await expect(drawer.getByText(/OPP-\d+/).first()).toBeVisible();
  await page.keyboard.press("Escape");
  await page.getByLabel("Measure").selectOption("presence");
  await expect(page.getByText("Unknown coverage", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: /Claims & Payment Integrity × .*: confirmed presence/ })).toBeVisible();
});

test("whitespace → opportunity → validation, lifecycle gate, plan, tracker", async ({ page }) => {
  await login(page);
  await page.getByRole("link", { name: "Whitespace Discovery" }).click();
  await expect(page.getByText("AI hypotheses and whitespace are not CRM pipeline")).toBeVisible();
  await page.locator("article").first().getByRole("button").first().click();
  await expect(page).toHaveURL(/\/opportunities\//);
  await expect(page.getByText("Lifecycle & commercial governance")).toBeVisible();
  await page.getByRole("button", { name: "Run validation" }).click();
  await expect(page.getByText(/validation: (passed|warnings|blocked)/)).toBeVisible();

  // Leadership approval with an "unknown" answer must be blocked by the backend.
  const card = page.locator("section", { hasText: "Leadership validation" });
  const selects = card.locator("select");
  const n = await selects.count();
  for (let i = 0; i < n - 1; i++) await selects.nth(i).selectOption(i === 0 ? "unknown" : "yes");
  await card.getByLabel("Outcome").selectOption("approved");
  await card.getByRole("button", { name: "Record" }).click();
  await expect(card.getByRole("alert")).toBeVisible();

  // A hypothesis cannot jump straight to qualified/CRM states: only allowed next states are offered.
  const next = page.getByLabel("Next state");
  const options = await next.locator("option").allTextContents();
  expect(options.join(" ")).not.toMatch(/qualification confirmed|won/);

  await page.getByRole("button", { name: "Generate plan" }).click();
  await page.getByRole("link", { name: /Plan v1/ }).click();
  await expect(page).toHaveURL(/\/tracker\?plan=/);
  await expect(page.getByText("Days 0–30 · First engagement")).toBeVisible();
  const accept = page.getByRole("button", { name: "Accept", exact: true }).first();
  await accept.click();
  await expect(page.getByText("accepted").first()).toBeVisible();
});

test("ASK STRATUM answers with grounded tables and sources", async ({ page }) => {
  await login(page);
  await page.getByRole("button", { name: "Ask STRATUM" }).click();
  const panel = page.getByRole("complementary", { name: "Ask STRATUM" });
  await panel.getByLabel("Question").fill("Show qualified and unqualified pipeline across practices");
  await panel.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(panel.getByText("answered")).toBeVisible({ timeout: 20_000 });
  await expect(panel.locator("table").first()).toBeVisible();
  await panel.getByLabel("Question").fill("where are our presence data gaps");
  await panel.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(panel.getByText(/tools: presence_gaps/)).toBeVisible({ timeout: 20_000 });
});

test("data studio upload → profile → preview → commit, and re-upload is idempotent", async ({ page }) => {
  await login(page);
  await page.getByRole("link", { name: "Data Studio" }).click();
  const csv = "Opportunity ID,Opportunity Name,Business Unit,Practice,TCV (USD M),Stage,Qualification\nE2E-1,Synthetic e2e deal,Member Experience,BPS,1.5,Prospect,Unqualified\n";
  await page.getByLabel("Upload file").setInputFiles({ name: "e2e_crm.csv", mimeType: "text/csv", buffer: Buffer.from(csv) });
  await page.getByLabel("Snapshot date").fill("2026-12-16");
  await page.getByRole("button", { name: "Upload & profile" }).click();
  const drawer = page.getByRole("dialog");
  await expect(drawer.getByText(/Sheet:/)).toBeVisible();
  await drawer.getByRole("button", { name: "Preview & validate" }).click();
  await expect(drawer.getByText("Validation summary")).toBeVisible();
  await drawer.getByRole("button", { name: "Commit", exact: true }).click();
  await expect(drawer.getByText("committed").first()).toBeVisible();
  await page.keyboard.press("Escape");
  await page.getByLabel("Upload file").setInputFiles({ name: "e2e_crm.csv", mimeType: "text/csv", buffer: Buffer.from(csv) });
  await page.getByRole("button", { name: "Upload & profile" }).click();
  await expect(page.getByText(/was already committed/)).toBeVisible();
  const d2 = page.getByRole("dialog");
  await d2.getByRole("button", { name: "Preview & validate" }).click();
  await d2.getByRole("button", { name: "Commit", exact: true }).click();
  await expect(d2.getByText(/Idempotent replay/)).toBeVisible();
});

test("agent command center runs a deterministic workflow and shows observable steps", async ({ page }) => {
  await login(page);
  await page.getByRole("link", { name: "Agent Command Center" }).click();
  await expect(page.getByText(/No LLM provider is configured/)).toBeVisible();
  await page.getByLabel("Workflow").selectOption("reconcile_crm");
  await page.getByRole("button", { name: "Start" }).click();
  const drawer = page.getByRole("dialog");
  await expect(drawer.getByText("pipeline", { exact: false }).first()).toBeVisible();
  await expect(drawer.getByText(/succeeded|awaiting review|partial/).first()).toBeVisible({ timeout: 30_000 });
});

test("knowledge explorer: graph nodes and evidence inspector provenance", async ({ page }) => {
  await login(page);
  await page.getByRole("link", { name: "Knowledge Explorer" }).click();
  await expect(page.getByText(/Nodes \(\d+\)/)).toBeVisible();
  await page.getByRole("tab", { name: "Evidence registry" }).click();
  await page.getByRole("row", { name: /Northwind synthetic annual report/ }).first().click();
  const insp = page.getByRole("dialog", { name: "Evidence Inspector" });
  await expect(insp.getByText("Source credibility")).toBeVisible();
  await expect(insp.getByText("Extraction confidence")).toBeVisible();
});

test("administration shows truthful, masked integration states", async ({ page }) => {
  await login(page);
  await page.getByRole("link", { name: "Administration" }).click();
  await page.getByRole("tab", { name: "integrations" }).click();
  await expect(page.getByText("not configured").first()).toBeVisible();
  await expect(page.locator("body")).not.toContainText(/sk-[A-Za-z0-9]{20,}/);
});

test("viewer without financial access: no admin nav, pipeline withheld, cannot reach other accounts", async ({ page, request }) => {
  await login(page, VIEWER);
  await expect(page.getByRole("link", { name: "Administration" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: /Verified TCS revenue/ })).toContainText("Withheld");
  const t = await token(request, VIEWER);
  const r = await request.get(`${API}/accounts/00000000-0000-0000-0000-000000000000/pipeline/summary`, { headers: { Authorization: `Bearer ${t}` } });
  expect(r.status()).toBe(404);
});

test("error state renders for a missing record", async ({ page }) => {
  await login(page);
  await page.goto("/opportunities/does-not-exist");
  await expect(page.getByRole("alert")).toBeVisible();
});

test("scoring policy: weights must sum to 100; draft requires approval before it becomes active", async ({ page }) => {
  await login(page);
  await page.getByRole("link", { name: "Administration" }).click();
  await page.getByRole("tab", { name: "scoring" }).click();
  const demand = page.getByLabel("Weight demand");
  const urgency = page.getByLabel("Weight urgency");
  await demand.fill("30");
  await expect(page.getByText("Total 105 / 100")).toBeVisible();
  await expect(page.getByRole("button", { name: "Propose policy" })).toBeDisabled();
  await urgency.fill("5");
  await page.getByRole("button", { name: "Propose policy" }).click();
  await expect(page.getByText(/Draft created/)).toBeVisible();
  const draftRow = page.getByRole("row", { name: /draft/ });
  await draftRow.getByRole("button", { name: "Approve" }).click();
  await expect(page.getByRole("row", { name: /demand 30/ }).getByText("active")).toBeVisible();
});
