import { afterEach, describe, expect, it, vi } from "vitest";

import {
  ApiError,
  parseEvidence,
  parseFamilies,
  parsePreview,
  parseRoster,
  parseTasks,
  replaceAmendmentText,
} from "./api";
import { createFakeBackend } from "./test/fakeBackend";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("preview parsing", () => {
  it("maps the gate and each route onto the names the app reads", () => {
    const preview = parsePreview({
      amendment_id: "A1",
      family_id: "F17",
      gate: {
        amendment_id: "A1",
        status: "qualifies",
        reason: null,
        detail: null,
        amendment_finding: "V17",
        report_finding: "V17",
        amendment_previous_classification: "likely pathogenic",
        amendment_revised_classification: "variant of uncertain significance",
        report_classification: "likely pathogenic",
        amendment_laboratory: "LAB-HCM-01",
        report_laboratory: "LAB-HCM-01",
      },
      reviews: [
        {
          person_id: "F17-P2",
          route: "review_discharge",
          reason: "the record states the finding was absent",
          citations: ["R1", "R2", "R3", "A1"],
          task_id: null,
        },
      ],
      issues: [],
    });

    expect(preview.gate?.status).toBe("qualifies");
    expect(preview.gate?.amendmentRevisedClassification).toBe(
      "variant of uncertain significance",
    );
    expect(preview.reviews[0].citations).toEqual(["R1", "R2", "R3", "A1"]);
    expect(preview.reviews[0].taskId).toBeNull();
  });

  it("refuses a route the app cannot render", () => {
    expect(() =>
      parsePreview({
        amendment_id: "A1",
        family_id: "F17",
        gate: null,
        reviews: [
          { person_id: "F17-P2", route: "resume_care", reason: "", citations: [] },
        ],
        issues: [],
      }),
    ).toThrow(ApiError);
  });

  it("refuses a reviews field that is not a list", () => {
    expect(() =>
      parsePreview({
        amendment_id: "A1",
        family_id: "F17",
        gate: null,
        reviews: "none",
        issues: [],
      }),
    ).toThrow(ApiError);
  });

  it("accepts a preview with no gate and no issues", () => {
    const preview = parsePreview({
      amendment_id: "A1",
      family_id: "F17",
      gate: null,
      reviews: [],
    });

    expect(preview.gate).toBeNull();
    expect(preview.issues).toEqual([]);
  });
});

describe("evidence parsing", () => {
  it("keeps the span and the claims each quote states", () => {
    const evidence = parseEvidence({
      record_id: "R2",
      record_kind: "report",
      document_type: "test_result",
      record_date: "2020-07-13",
      person_id: "F17-P2",
      laboratory_id: "LAB-HCM-01",
      text: "Targeted familial analysis for V17 was negative.",
      quotes: [
        {
          start: 0,
          end: 48,
          quote: "Targeted familial analysis for V17 was negative.",
          claims: ["variant_key", "test_result"],
        },
      ],
      issues: [],
    });

    expect(evidence.quotes[0].claims).toContain("test_result");
    expect(
      evidence.text.slice(evidence.quotes[0].start, evidence.quotes[0].end),
    ).toBe(evidence.quotes[0].quote);
  });
});

describe("roster and task parsing", () => {
  it("reads the family IDs the switch is drawn from", () => {
    const families = parseFamilies([
      { family_id: "F17" },
      { family_id: "F99" },
    ]);

    expect(families.map((family) => family.familyId)).toEqual(["F17", "F99"]);
    expect(() => parseFamilies([{ family: "F17" }])).toThrow();
  });

  it("reads the explicit edges the tree is drawn from", () => {
    const roster = parseRoster({
      family_id: "F17",
      people: [
        { person_id: "F17-P1", family_id: "F17", display_name: "Parent" },
        { person_id: "F17-P2", family_id: "F17", display_name: "Maya" },
      ],
      links: [
        {
          person_id: "F17-P2",
          relative_person_id: "F17-P1",
          relationship: "child_of",
        },
      ],
    });

    expect(roster.people).toHaveLength(2);
    expect(roster.links[0].relativePersonId).toBe("F17-P1");
  });

  it("keeps every recorded decision in a task's history", () => {
    const tasks = parseTasks([
      {
        task_id: "A1-F17-P2-review_discharge",
        family_id: "F17",
        amendment_id: "A1",
        person_id: "F17-P2",
        review_type: "review_discharge",
        owner: "Inherited heart service",
        reviewer: "Demo counselor",
        decision: "assign",
        source_refs: ["R1", "R2", "R3", "A1"],
        evidence: [
          {
            reference: { document_id: "R2", quote: "negative", locator: "document" },
            kind: "report",
            record_date: "2020-07-13",
          },
        ],
        created_at: "2026-12-15T10:00:00+00:00",
        updated_at: "2026-12-15T10:00:00+00:00",
        history: [
          {
            task_id: "A1-F17-P2-review_discharge",
            action: "assigned",
            reviewer: "Demo counselor",
            owner: "Inherited heart service",
            decision: "assign",
            source_refs: ["R1", "R2", "R3", "A1"],
            evidence: [],
            recorded_at: "2026-12-15T10:00:00+00:00",
            superseded_at: null,
          },
        ],
      },
    ]);

    expect(tasks[0].sourceRefs).toEqual(["R1", "R2", "R3", "A1"]);
    expect(tasks[0].evidence[0].documentId).toBe("R2");
    expect(tasks[0].history[0].action).toBe("assigned");
  });
});

describe("writes", () => {
  it("sends the pasted text to the amendment's own route", async () => {
    const backend = createFakeBackend();
    vi.stubGlobal("fetch", backend.fetch);

    const amendment = await replaceAmendmentText("F17", "A1", "Amendment to R1.");

    expect(amendment.originalText).toBe("Amendment to R1.");
    const call = backend.calls.at(-1);
    expect(call?.method).toBe("PUT");
    expect(call?.path).toBe("/api/families/F17/amendments/A1/text");
  });

  it("carries the server's code and status on a refusal", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 409,
        json: async () => ({
          code: "conflicting_ids",
          detail: "document R71-1 is not part of the selected family",
        }),
      }),
    );

    await expect(replaceAmendmentText("F17", "A1", "text")).rejects.toMatchObject({
      status: 409,
      code: "conflicting_ids",
    });
  });
});
