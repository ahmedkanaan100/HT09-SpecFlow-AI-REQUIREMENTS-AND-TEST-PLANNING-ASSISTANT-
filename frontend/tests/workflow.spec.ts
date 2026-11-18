import { test, expect, type Page } from "@playwright/test";
import fs from "node:fs/promises";
import path from "node:path";

const api = "http://127.0.0.1:8000";
const sample = (name: string) => path.resolve("../detection/samples", name);
const evidence = process.env.SPECFLOW_EVIDENCE_DIR;
async function shot(page: Page, filename: string) {
  if (evidence) {
    await fs.mkdir(path.join(evidence, "screenshots"), { recursive: true });
    await page.screenshot({
      path: path.join(evidence, "screenshots", filename),
      fullPage: true,
    });
  }
}
async function upload(page: Page, name: string) {
  await page
    .getByRole("button", { name: "Upload Document", exact: true })
    .click();
  await page.locator('input[type="file"]').setInputFiles(sample(name));
  await expect(page.getByRole("status")).toContainText(
    /Analysed \d+ requirements/,
  );
}
// Next.js mounts an empty role="alert" route announcer; exclude it so alert assertions stay strict.
const appAlert = (page: Page) =>
  page.locator('[role="alert"]:not(#__next-route-announcer__)');
async function connected(page: Page) {
  await page.goto("/");
  await expect(
    page.getByText(/Live API · mock detection|Detection API connected/).first(),
  ).toBeVisible();
}

// Uses real HTTP requests through the application to an isolated mock-backed SQLite database.
test("complete upload, multi-finding review, refresh, test review, matrix and downloaded report", async ({
  page,
  request,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await connected(page);
  await page.getByRole("button", { name: "Requirements", exact: true }).click();
  await expect(
    page.getByText("No requirements analysed yet. Upload a document to begin."),
  ).toBeVisible();
  await upload(page, "week8_review_v1.txt");
  await expect(page.getByRole("status")).toContainText(
    "offline mock detection, not LLM results",
  );
  await shot(page, "01-upload-analysis.png");
  const workspace = await (await request.get(`${api}/api/workspace`)).json();
  const req = workspace.requirements.find((r: { text: string }) =>
    r.text.includes("appropriate staff"),
  );
  const linked = workspace.findings.filter(
    (f: { requirement_id: string }) => f.requirement_id === req.requirement_id,
  );
  expect(linked.length).toBeGreaterThanOrEqual(2);
  const accept = linked[0],
    edit = linked[1];
  const reject = workspace.findings.find(
    (f: { requirement_id: string }) => f.requirement_id !== req.requirement_id,
  );
  await page.getByRole("button", { name: "Requirements", exact: true }).click();
  await expect(page.getByText("4 requirements", { exact: true })).toBeVisible();
  await page
    .getByText("View extracted source", { exact: true })
    .first()
    .click();
  await expect(page.getByText(/Document characters/).first()).toBeVisible();
  await shot(page, "02-requirements-source.png");
  await page
    .getByRole("button", { name: "Findings & Review", exact: true })
    .click();
  const acceptedCard = page.locator(`[data-finding-id="${accept.finding_id}"]`);
  await acceptedCard
    .getByText("View extracted source", { exact: true })
    .click();
  await expect(acceptedCard.locator("mark").first()).toHaveText(
    accept.evidence_quote,
  );
  await shot(page, "03-evidence-and-tests.png");
  await acceptedCard
    .getByRole("button", { name: "Accept", exact: true })
    .click();
  await expect(
    acceptedCard.getByRole("button", { name: "✓ Accepted", exact: true }),
  ).toBeVisible();
  const editCard = page.locator(`[data-finding-id="${edit.finding_id}"]`);
  await editCard
    .getByRole("button", { name: "Edit", exact: true })
    .first()
    .click();
  await editCard
    .getByRole("textbox", { name: "Finding explanation" })
    .fill("Reviewer: require notification within 2 seconds.");
  await expect(
    page.getByRole("button", { name: "Traceability", exact: true }),
  ).toBeDisabled();
  await editCard.getByRole("button", { name: "Done", exact: true }).click();
  await expect(
    editCard.getByText("Decision saved: Changed", { exact: true }),
  ).toBeVisible();
  const rejectedCard = page.locator(`[data-finding-id="${reject.finding_id}"]`);
  await rejectedCard
    .getByRole("button", { name: "Reject", exact: true })
    .click();
  await expect(
    rejectedCard.getByText("Decision saved: Rejected", { exact: true }),
  ).toBeVisible();
  const approvedTest = workspace.test_cases.find(
    (t: { finding_id: string }) => t.finding_id === accept.finding_id,
  );
  const testCard = page.locator(
    `[data-test-id="${approvedTest.test_case_id}"]`,
  );
  await testCard
    .getByRole("button", { name: "Edit test", exact: true })
    .click();
  await testCard
    .getByRole("textbox", { name: "Test title", exact: true })
    .fill("Reviewer notification boundary test");
  await testCard
    .getByRole("button", { name: "Save test", exact: true })
    .click();
  await expect(
    testCard.getByText("Test review: changed", { exact: true }),
  ).toBeVisible();
  await testCard
    .getByRole("button", { name: "Approve test", exact: true })
    .click();
  await expect(
    testCard.getByText("Test review: approved", { exact: true }),
  ).toBeVisible();
  await page.reload();
  await expect(
    page.getByText(/Live API · mock detection/).first(),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Findings & Review", exact: true })
    .click();
  await expect(
    acceptedCard.getByText("Decision saved: Accepted", { exact: true }),
  ).toBeVisible();
  await expect(
    editCard.getByText("Reviewer: require notification within 2 seconds.", {
      exact: true,
    }),
  ).toBeVisible();
  await expect(
    rejectedCard.getByText("Decision saved: Rejected", { exact: true }),
  ).toBeVisible();
  await expect(
    testCard.getByText("Test review: approved", { exact: true }),
  ).toBeVisible();
  await shot(page, "04-decisions-after-refresh.png");
  await page.getByRole("button", { name: "Traceability", exact: true }).click();
  await expect(page.getByTestId("traceability-row")).toHaveCount(4);
  await expect(
    page.getByText("Checked · no issues found", { exact: true }).first(),
  ).toBeVisible();
  await expect(
    page.getByText("Excluded from eligible coverage", { exact: true }),
  ).toBeVisible();
  await page.setViewportSize({ width: 480, height: 900 });
  const width = await page.evaluate(() => ({
    page: document.documentElement.scrollWidth,
    viewport: innerWidth,
  }));
  expect(width.page).toBeLessThanOrEqual(width.viewport);
  await expect(
    page
      .getByText("Linked tests & review", { exact: true })
      .filter({ visible: true })
      .first(),
  ).toBeVisible();
  await page.setViewportSize({ width: 1440, height: 1000 });
  await shot(page, "05-traceability-matrix.png");
  const downloadEvent = page.waitForEvent("download");
  await page.getByRole("button", { name: "Export JSON", exact: true }).click();
  const download = await downloadEvent;
  expect(download.suggestedFilename()).toBe(
    "specflow-traceability-week8_review_v1.json",
  );
  const file = await download.path();
  const report = JSON.parse(await fs.readFile(file!, "utf8"));
  expect(report.provenance.validation_mode).toBe("offline_mock");
  expect(report.requirements).toHaveLength(4);
  expect(report.traceability).toHaveLength(4);
  expect(report.test_cases).toHaveLength(workspace.test_cases.length);
  expect(
    report.findings.find(
      (f: { finding_id: string }) => f.finding_id === accept.finding_id,
    ).status,
  ).toBe("accepted");
  expect(
    report.findings.find(
      (f: { finding_id: string }) => f.finding_id === edit.finding_id,
    ).status,
  ).toBe("changed");
  expect(
    report.test_cases.find(
      (t: { test_case_id: string }) =>
        t.test_case_id === approvedTest.test_case_id,
    ).status,
  ).toBe("approved");
  expect(
    report.traceability.some(
      (r: { finding_ids: string[]; test_case_ids: string[] }) =>
        !r.finding_ids.length && r.test_case_ids.length,
    ),
  ).toBe(true);
  if (evidence) {
    await fs.mkdir(path.join(evidence, "reports"), { recursive: true });
    await download.saveAs(
      path.join(evidence, "reports", "initial-traceability-report.json"),
    );
  }
  await shot(page, "06-report-exported.png");
  await page
    .getByRole("button", { name: "Findings & Review", exact: true })
    .click();
  await page
    .getByRole("button", { name: "Regenerate Test Cases", exact: true })
    .click();
  await expect(page.getByRole("status")).toContainText(
    "Test cases regenerated",
  );
  await expect(
    testCard.getByText("Test review: approved", { exact: true }),
  ).toBeVisible();
  expect(errors).toEqual([]);
});

test("revised document preserves unchanged reviews, clears obsolete links and archives prior version", async ({
  page,
  request,
}) => {
  await connected(page);
  await upload(page, "week8_review_v2.txt");
  const ws = await (await request.get(`${api}/api/workspace`)).json();
  const retained = ws.requirements.find((r: { text: string }) =>
    r.text.includes("appropriate staff"),
  );
  expect(
    ws.findings.some(
      (f: { requirement_id: string; status: string }) =>
        f.requirement_id === retained.requirement_id && f.status === "accepted",
    ),
  ).toBe(true);
  expect(
    ws.requirements.every((r: { version: string }) => r.version === "v2"),
  ).toBe(true);
  const ids = new Set(
    ws.requirements.map((r: { requirement_id: string }) => r.requirement_id),
  );
  const fids = new Set(
    ws.findings.map((f: { finding_id: string }) => f.finding_id),
  );
  expect(
    ws.test_cases.every(
      (t: { requirement_id: string; finding_id: string }) =>
        ids.has(t.requirement_id) && (!t.finding_id || fids.has(t.finding_id)),
    ),
  ).toBe(true);
  expect(
    (await (await request.get(`${api}/api/versions`)).json()).length,
  ).toBeGreaterThan(0);
  await page.getByRole("button", { name: "Traceability", exact: true }).click();
  await expect(page.getByTestId("traceability-row")).toHaveCount(4);
  await shot(page, "07-revised-document.png");
});

test("upload error retains the last successful workspace", async ({ page }) => {
  await connected(page);
  await page
    .locator('input[type="file"]')
    .setInputFiles({
      name: "bad.json",
      mimeType: "application/json",
      buffer: Buffer.from("{bad json"),
    });
  await expect(appAlert(page)).toContainText("Analysis failed:");
  await page.getByRole("button", { name: "Traceability", exact: true }).click();
  await expect(page.getByTestId("traceability-row")).toHaveCount(4);
});

test("failed review is visible and never displayed as saved", async ({
  page,
  request,
}) => {
  // Self-contained: start from a freshly analysed sample so a pending finding exists,
  // whatever earlier tests in this run did to the shared database.
  expect((await request.post(`${api}/api/analyze/sample`)).ok()).toBeTruthy();
  await connected(page);
  await page
    .getByRole("button", { name: "Findings & Review", exact: true })
    .click();
  const card = page
    .locator("[data-finding-id]")
    .filter({
      has: page.getByRole("button", { name: "Reject", exact: true }),
    })
    .first();
  await page.route("**/api/findings/*", (route) =>
    route.fulfill({
      status: 503,
      contentType: "application/json",
      body: JSON.stringify({ detail: "Injected review failure" }),
    }),
  );
  await card.getByRole("button", { name: "Reject", exact: true }).click();
  await expect(appAlert(page)).toContainText("Decision not saved:");
  await expect(
    card.getByRole("button", { name: "✓ Rejected", exact: true }),
  ).toHaveCount(0);
});

test("loading state and offline demo are explicit, with export and review disabled", async ({
  page,
}) => {
  let release!: () => void;
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route("**/api/workspace", async (route) => {
    await gate;
    await route.abort();
  });
  await page.goto("/");
  await expect(
    page.getByText("Loading saved workspace…", { exact: true }),
  ).toBeVisible();
  release();
  await expect(appAlert(page)).toContainText(
    "Demo records are read only",
  );
  await page.getByRole("button", { name: "Traceability", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "Export JSON", exact: true }),
  ).toBeDisabled();
  await page
    .getByRole("button", { name: "Findings & Review", exact: true })
    .click();
  await expect(
    page.getByRole("button", { name: "Accept", exact: true }).first(),
  ).toBeDisabled();
});

// Runs last: it replaces the workspace that the tests above share.
test("a PDF upload shows each requirement highlighted on the original page", async ({
  page,
  request,
}) => {
  await connected(page);
  await page
    .getByRole("button", { name: "Upload Document", exact: true })
    .click();
  await page
    .locator('input[type="file"]')
    .setInputFiles(
      path.resolve("../extraction/samples/door_controller_spec_v1.pdf"),
    );
  await expect(page.getByRole("status")).toContainText(
    /Analysed \d+ requirements/,
  );
  const doc = await (await request.get(`${api}/api/document`)).json();
  expect(doc.matches_workspace).toBe(true);
  await page.getByRole("button", { name: "Requirements", exact: true }).click();
  await page.getByText("View on PDF", { exact: true }).nth(2).click();
  const view = page.getByTestId("pdf-source-view").first();
  await expect(view.locator("figcaption").first()).toHaveText("Page 1");
  await expect(view.getByTestId("pdf-highlight-box")).toHaveCount(2);
  await expect(
    view.getByRole("img", { name: /Page 1 of door_controller_spec_v1.pdf/ }),
  ).toBeVisible();
  await expect(appAlert(page)).toHaveCount(0);
  await shot(page, "08-view-on-pdf.png");
});

// Runs last: the guided demo replaces the workspace with the pre-loaded specification.
test("the corner assistant answers on any tab and the guided demo tours every tab", async ({
  page,
}) => {
  await connected(page);
  await page.getByRole("button", { name: "Traceability", exact: true }).click();
  await page.getByRole("button", { name: "Ask SpecFlow", exact: true }).click();
  const dock = page.getByTestId("assistant-dock");
  await dock
    .getByRole("button", { name: "Which findings are still pending?", exact: true })
    .click();
  await expect(
    dock
      .getByTestId("assistant-exchange")
      .last()
      .getByText(/^Answered (offline|by the model)$/),
  ).toBeVisible();
  await dock.getByRole("tab", { name: "Guided demo", exact: true }).click();
  await dock.getByLabel(/Quick run/).check();
  await dock.getByRole("button", { name: "Start guided demo", exact: true }).click();
  const step = dock.getByTestId("guided-demo-step");
  await expect(step).toContainText("Step 1 of 7");
  await expect(step).toContainText("extraction found 16 requirements");
  const tabs = [
    "Upload Document",
    "Requirements",
    "Findings & Review",
    "Findings & Review",
    "Traceability",
    "Live Runs",
  ];
  for (const name of tabs) {
    await expect(
      page.getByRole("button", { name, exact: true }),
    ).toHaveAttribute("aria-current", "page");
    if (name === "Requirements")
      await expect(page.getByTestId("pdf-highlight-box").first()).toBeVisible();
    await step.getByRole("button", { name: "Next", exact: true }).click();
  }
  await expect(step).toContainText("Step 7 of 7");
  await shot(page, "09-guided-demo.png");
  await step.getByRole("button", { name: "Finish", exact: true }).click();
  await expect(
    dock.getByRole("tab", { name: "Chat", exact: true }),
  ).toHaveAttribute("aria-selected", "true");
  await expect(appAlert(page)).toHaveCount(0);
});
