import { expect, test } from "@playwright/test";

/**
 * The counselor's flow, in a real browser against the real API.
 *
 * It answers issue #10's acceptance criteria in order: why Maya appeared, what
 * Eli's and Jo's records show instead, that a different variant removes the
 * match, and that an assignment survives a reload.
 */
test("a counselor can verify every link and assign the review", async ({ page }) => {
  await page.goto("/");

  await expect(page.getByText("Synthetic demo data.")).toBeVisible();

  const tree = page.getByTestId("family-tree");
  await expect(tree.getByRole("button", { name: "Parent, Source case" })).toBeVisible();
  await expect(tree.getByRole("button", { name: "Maya, Review discharge" })).toBeVisible();

  await expect(page.getByTestId("gate-verdict")).toHaveAttribute(
    "data-status",
    "qualifies",
  );
  const wording = page.getByTestId("change-terms");
  await expect(wording).toContainText("likely pathogenic");
  await expect(wording).toContainText("variant of uncertain significance");

  const maya = page.getByTestId("review-F17-P2-review_discharge");
  await expect(maya.getByTestId("route-label")).toHaveText("Review prior discharge");
  for (const citation of ["R1", "R2", "R3", "A1"]) {
    await expect(maya.getByRole("button", { name: citation, exact: true })).toBeVisible();
  }

  await expect(page.getByTestId("review-F17-P3-reconcile_active").getByTestId("route-label")).toHaveText(
    "Reconcile existing care",
  );
  await expect(page.getByTestId("review-F17-P4-missing_evidence").getByTestId("route-label")).toHaveText(
    "Request evidence",
  );

  await maya.getByRole("button", { name: "R3", exact: true }).click();
  const source = page.getByTestId("document-text");
  await expect(source).toContainText("discharged her from routine HCM surveillance");
  await expect(page.getByTestId("quote").first()).toContainText(
    "discharged her from routine HCM",
  );

  await page.getByRole("button", { name: "Same gene · V18" }).click();
  await expect(page.getByTestId("gate-reason")).toHaveText("Different finding");
  await expect(page.getByTestId("no-match")).toBeVisible();
  await expect(page.getByTestId("worklist-count")).toHaveText("0 relatives");
  await expect(page.getByTestId("change-terms")).toContainText("V18");

  await page.getByRole("button", { name: "As issued · V17" }).click();
  await expect(page.getByTestId("worklist-count")).toHaveText("3 relatives");

  await maya.getByRole("button", { name: "Assign review" }).click();
  await maya.getByRole("textbox", { name: "Owner", exact: true }).fill("Inherited heart service");
  await maya.getByRole("textbox", { name: "Reviewer", exact: true }).fill("Dr Ada Chen");
  await maya.getByRole("button", { name: "Record decision" }).click();

  const task = page.getByTestId("task-F17-P2");
  await expect(task).toContainText("Inherited heart service");
  await expect(task.getByTestId("task-decision")).toHaveText("assign");
  await expect(task).toContainText("Assigned by Dr Ada Chen");

  await page.reload();

  const reloaded = page.getByTestId("task-F17-P2");
  await expect(reloaded).toContainText("Inherited heart service");
  await expect(reloaded).toContainText("Assigned by Dr Ada Chen");
  await expect(
    page.getByTestId("review-F17-P2-review_discharge").getByTestId("review-task"),
  ).toContainText("Inherited heart service");

  // A record the clinic can change, and the contradiction that follows.
  await page.getByTestId("review-F17-P2-review_discharge").getByRole("button", { name: "R2", exact: true }).click();
  const recordVersions = page.getByTestId("record-versions");
  await recordVersions.getByRole("button", { name: "Testing declined" }).click();
  await expect(
    page.getByTestId("review-F17-P2-manual_review").getByTestId("route-label"),
  ).toHaveText("Manual review");
  await expect(page.getByTestId("review-F17-P2-manual_review")).toContainText(
    "not_tested",
  );
  const current = page.getByTestId("review-F17-P2-manual_review");
  await expect(current.getByTestId("review-task")).toHaveCount(0);
  const historical = page.getByTestId("historical-assignments");
  const kept = historical.getByTestId("review-F17-P2-review_discharge");
  await expect(kept).toBeVisible();
  await expect(kept.getByTestId("review-task")).toContainText(
    "Inherited heart service",
  );
  await recordVersions.getByRole("button", { name: "As stored · negative" }).click();
  await expect(
    page.getByTestId("review-F17-P2-review_discharge").getByTestId("route-label"),
  ).toHaveText("Review prior discharge");

  // A discharge that states no reason keeps the missing reason on the card.
  await page.getByTestId("review-F17-P2-review_discharge").getByRole("button", { name: "R3", exact: true }).click();
  await recordVersions.getByRole("button", { name: "No reason documented" }).click();
  const unexplained = page.getByTestId("review-F17-P2-missing_evidence");
  await expect(unexplained.getByTestId("route-label")).toHaveText("Request evidence");
  await expect(unexplained.getByTestId("review-reason")).toContainText(
    "states no reason tied to the amended finding",
  );
  await recordVersions.getByRole("button", { name: "As stored · HCM discharge" }).click();
  await expect(
    page.getByTestId("review-F17-P2-review_discharge").getByTestId("route-label"),
  ).toHaveText("Review prior discharge");

  await page.getByRole("button", { name: "F71 · isolation" }).click();
  await expect(page.getByTestId("no-amendment")).toBeVisible();
  await expect(page.getByTestId("worklist-count")).toHaveText("0 relatives");
  await expect(page.getByTestId("review-F17-P2-review_discharge")).toHaveCount(0);
});

/** A second family to upload, built the way an export is: re-keyed IDs,
 * the same synthetic wording. Nothing in it exists in the seeded roster. */
const UPLOADED_FAMILY = {
  family_id: "F99",
  people: [
    { person_id: "F99-P1", display_name: "Parent" },
    { person_id: "F99-P2", display_name: "Maya" },
    { person_id: "F99-P3", display_name: "Eli" },
    { person_id: "F99-P4", display_name: "Jo" },
  ],
  links: [
    { person_id: "F99-P2", relative_person_id: "F99-P1", relationship: "child_of" },
    { person_id: "F99-P3", relative_person_id: "F99-P1", relationship: "child_of" },
    { person_id: "F99-P4", relative_person_id: "F99-P1", relationship: "child_of" },
  ],
  documents: [
    {
      document_id: "R91",
      person_id: "F99-P1",
      document_type: "lab_report",
      document_date: "2019-03-05",
      original_text:
        "HCM panel. Our finding V17 in MYBPC3 is classified as likely " +
        "pathogenic. No second pathogenic or likely pathogenic finding was reported.",
      source_location: "upload/f99#R91",
      laboratory_id: "LAB-HCM-01",
    },
    {
      document_id: "R92",
      person_id: "F99-P2",
      document_type: "test_result",
      document_date: "2020-07-13",
      original_text: "Targeted familial analysis for V17 was negative.",
      source_location: "upload/f99#R92",
      laboratory_id: "LAB-HCM-01",
    },
  ],
  amendments: [
    {
      amendment_id: "A91",
      names_report_id: "R91",
      document_date: "2026-12-14",
      original_text:
        "Amendment to R91. For family F99, MYBPC3 finding V17 is revised from " +
        "likely pathogenic to a variant of uncertain significance. This replaces " +
        "the classification issued 2019-03-05.",
      source_location: "upload/f99#A91",
      laboratory_id: "LAB-HCM-01",
    },
  ],
};

test("an uploaded family is listed, read verbatim and not routed offline", async ({
  page,
  request,
}) => {
  // The seeded API the run started, on the port playwright.config owns.
  const uploaded = await request.post(
    "http://127.0.0.1:8077/api/families/F99/import",
    { data: UPLOADED_FAMILY },
  );
  expect(uploaded.ok()).toBeTruthy();

  await page.goto("/");
  await page.getByRole("button", { name: "F99", exact: true }).click();

  const tree = page.getByTestId("family-tree");
  await expect(tree.getByRole("button", { name: "Parent, Source case" })).toBeVisible();
  await expect(
    tree.getByRole("button", { name: "Maya, No claim in record" }),
  ).toBeVisible();

  // Offline, extraction holds no draft for a new family's texts, so the
  // records are shown word for word and no relative is routed.
  await expect(page.getByTestId("gate-reason")).toHaveText("Amendment not read");
  await expect(page.getByTestId("amendment-issues")).toContainText(
    "unsupported_fixture",
  );
  await expect(page.getByTestId("worklist-count")).toHaveText("0 relatives");
  await expect(page.getByTestId("amendment-text")).toContainText(
    "For family F99",
  );

  await tree.getByRole("button", { name: "Parent, Source case" }).click();
  await page.getByRole("button", { name: /R91/ }).click();
  await expect(page.getByTestId("document-text")).toContainText(
    "Our finding V17 in MYBPC3",
  );
});

test("the evaluation view shows methods, provenance and an inspectable failure", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Evaluation" }).click();

  const challenge = page.getByTestId("results-challenge");
  await expect(challenge).toBeVisible();
  await expect(
    page.getByTestId("split-flag-challenge-reused_after_tuning"),
  ).toContainText("reused after tuning");
  await expect(
    page.getByTestId("split-flag-fresh-repeat_run_not_fresh_holdout"),
  ).toContainText("not a fresh holdout");
  await expect(
    page.getByTestId("split-flag-unseen-3-reused_after_reading"),
  ).toContainText("reused after reading");
  await expect(page.getByTestId("split-unseen-3")).toHaveAttribute(
    "data-provenance",
    "reused_after_reading",
  );
  await expect(page.getByTestId("eval-model")).toContainText("inkling-2-mini");
  await expect(page.getByTestId("cost-model-challenge")).toContainText("unavailable");
  await expect(page.getByTestId("tokens-kinrecall-challenge")).toContainText(
    "unavailable",
  );
  await expect(page.getByTestId("pair-K219-K359")).toBeVisible();

  const failure = page.getByTestId("failure-challenge-K221-P178");
  await failure.locator("summary").click();
  await expect(failure).toContainText("the basis for stopping family HCM follow-up");
});
