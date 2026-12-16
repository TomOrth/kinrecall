import { describe, expect, it } from "vitest";

import type {
  Amendment,
  DocumentMeta,
  FamilyRoster,
  PersonReview,
} from "./api";
import { splitQuotes } from "./components/EvidencePane";
import {
  currentReviews,
  currentVersionId,
  defaultPersonId,
  historicalReviews,
  reviewByPerson,
  sourcePersonId,
  taskByKey,
  taskKey,
  timelineFor,
  treeLayout,
  type Workbench,
} from "./workbench";

const roster: FamilyRoster = {
  familyId: "F17",
  people: [
    { personId: "F17-P1", familyId: "F17", displayName: "Parent" },
    { personId: "F17-P2", familyId: "F17", displayName: "Maya" },
    { personId: "F17-P3", familyId: "F17", displayName: "Eli" },
    { personId: "F17-P4", familyId: "F17", displayName: "Jo" },
  ],
  links: [
    { personId: "F17-P2", relativePersonId: "F17-P1", relationship: "child_of" },
    { personId: "F17-P3", relativePersonId: "F17-P1", relationship: "child_of" },
    { personId: "F17-P4", relativePersonId: "F17-P1", relationship: "child_of" },
  ],
};

const documents: DocumentMeta[] = [
  {
    documentId: "R1",
    familyId: "F17",
    personId: "F17-P1",
    documentType: "lab_report",
    documentDate: "2019-03-05",
    sourceLocation: "seed/f17#R1",
    laboratoryId: "LAB-HCM-01",
  },
  {
    documentId: "R3",
    familyId: "F17",
    personId: "F17-P2",
    documentType: "discharge_letter",
    documentDate: "2020-08-04",
    sourceLocation: "seed/f17#R3",
    laboratoryId: null,
  },
  {
    documentId: "R2",
    familyId: "F17",
    personId: "F17-P2",
    documentType: "test_result",
    documentDate: "2020-07-13",
    sourceLocation: "seed/f17#R2",
    laboratoryId: "LAB-HCM-01",
  },
];

const amendment: Amendment = {
  amendmentId: "A1",
  familyId: "F17",
  namesReportId: "R1",
  status: "staged",
  documentDate: "2026-12-14",
  sourceLocation: "seed/f17#A1",
  laboratoryId: "LAB-HCM-01",
  originalText: "Amendment to R1.",
};

const maya: PersonReview = {
  personId: "F17-P2",
  route: "review_discharge",
  reason: "the record states the finding was absent",
  citations: ["R1", "R2", "R3", "A1"],
  taskId: null,
  historical: false,
};

function workbench(): Workbench {
  return {
    familyId: "F17",
    roster,
    documents,
    amendments: [
      {
        amendmentId: "A1",
        familyId: "F17",
        namesReportId: "R1",
        status: "staged",
        documentDate: "2026-12-14",
        sourceLocation: "seed/f17#A1",
        laboratoryId: "LAB-HCM-01",
      },
    ],
    amendment,
    versions: [
      { versionId: "as-issued", label: "As issued", detail: "", text: "Amendment to R1." },
      { versionId: "v18", label: "V18", detail: "", text: "Amendment to R1, V18." },
    ],
    preview: {
      amendmentId: "A1",
      familyId: "F17",
      gate: null,
      reviews: [maya],
      issues: [],
    },
    tasks: [],
  };
}

describe("tree layout", () => {
  it("puts the parent in the first row and the children in the second", () => {
    const layout = treeLayout(roster, new Map([["F17-P2", maya]]), "F17-P1");

    const parent = layout.nodes.find((node) => node.person.personId === "F17-P1");
    const mayaNode = layout.nodes.find((node) => node.person.personId === "F17-P2");
    expect(parent?.generation).toBe(0);
    expect(mayaNode?.generation).toBe(1);
    expect(layout.generations).toBe(2);
    expect(layout.edges).toHaveLength(3);
  });

  it("marks the source case and the route each relative has", () => {
    const layout = treeLayout(roster, new Map([["F17-P2", maya]]), "F17-P1");

    const parent = layout.nodes.find((node) => node.person.personId === "F17-P1");
    const mayaNode = layout.nodes.find((node) => node.person.personId === "F17-P2");
    const jo = layout.nodes.find((node) => node.person.personId === "F17-P4");
    expect(parent?.isSource).toBe(true);
    expect(parent?.route).toBeNull();
    expect(mayaNode?.route).toBe("review_discharge");
    expect(jo?.route).toBeNull();
  });

  it("gives every person in a row a distinct slot", () => {
    const layout = treeLayout(roster, new Map(), null);
    const slots = layout.nodes
      .filter((node) => node.generation === 1)
      .map((node) => node.slot);
    expect(new Set(slots).size).toBe(slots.length);
  });

  it("does not recurse forever on a roster that names a cycle", () => {
    const cyclic: FamilyRoster = {
      familyId: "F17",
      people: roster.people.slice(0, 2),
      links: [
        { personId: "F17-P1", relativePersonId: "F17-P2", relationship: "child_of" },
        { personId: "F17-P2", relativePersonId: "F17-P1", relationship: "child_of" },
      ],
    };

    const layout = treeLayout(cyclic, new Map(), null);

    expect(layout.nodes).toHaveLength(2);
  });
});

describe("source case", () => {
  it("is the person who holds the report the amendment names", () => {
    expect(sourcePersonId(documents, amendment)).toBe("F17-P1");
  });

  it("is unknown when the amendment names no report in the family", () => {
    expect(
      sourcePersonId(documents, { ...amendment, namesReportId: "R99" }),
    ).toBeNull();
    expect(sourcePersonId(documents, null)).toBeNull();
  });
});

describe("timeline", () => {
  it("lists the relative's records in date order, then the amendment", () => {
    const entries = timelineFor(documents, "F17-P2", amendment, maya);

    expect(entries.map((entry) => entry.recordId)).toEqual([
      "R1",
      "R2",
      "R3",
      "A1",
    ]);
    expect(entries.map((entry) => entry.cited)).toEqual([true, true, true, true]);
    expect(entries.at(-1)?.isAmendment).toBe(true);
  });

  it("names the owner of a cited record that belongs to someone else", () => {
    const entries = timelineFor(documents, "F17-P2", amendment, maya);

    expect(entries[0].ownerId).toBe("F17-P1");
    expect(entries[1].ownerId).toBe("F17-P2");
    expect(entries.at(-1)?.ownerId).toBeNull();
  });

  it("leaves out a record from another person that the route did not cite", () => {
    const entries = timelineFor(documents, "F17-P2", amendment, {
      ...maya,
      citations: ["R2"],
    });

    expect(entries.map((entry) => entry.recordId)).toEqual(["R2", "R3", "A1"]);
    expect(entries.map((entry) => entry.cited)).toEqual([true, false, false]);
  });
});

describe("current routes and kept assignments", () => {
  it("keeps the current recommendation separate from a historical assignment", () => {
    const current: PersonReview = {
      personId: "F17-P2",
      route: "manual_review",
      reason: "the stored result says not_tested",
      citations: ["R1", "R2", "R3"],
      taskId: null,
      historical: false,
    };
    const historical: PersonReview = {
      ...maya,
      taskId: "A1-F17-P2-review_discharge",
      historical: true,
    };
    const preview = {
      amendmentId: "A1",
      familyId: "F17",
      gate: null,
      reviews: [current, historical],
      issues: [],
    };

    expect(currentReviews(preview)).toEqual([current]);
    expect(historicalReviews(preview)).toEqual([historical]);
    expect(reviewByPerson(preview).get("F17-P2")).toEqual(current);
  });

  it("keys tasks by amendment, person and review type", () => {
    const task = {
      taskId: "A1-F17-P2-review_discharge",
      familyId: "F17",
      amendmentId: "A1",
      personId: "F17-P2",
      reviewType: "review_discharge" as const,
      owner: "Inherited heart service",
      reviewer: "Demo counselor",
      decision: "assign" as const,
      sourceRefs: ["R1", "R2", "R3", "A1"],
      evidence: [],
      createdAt: "2026-12-15T10:00:00+00:00",
      updatedAt: "2026-12-15T10:00:00+00:00",
      history: [],
    };
    const other = {
      ...task,
      taskId: "A1-F17-P2-manual_review",
      reviewType: "manual_review" as const,
    };

    const tasks = taskByKey([task, other]);

    expect(tasks.get(taskKey("A1", "F17-P2", "review_discharge"))).toEqual(task);
    expect(tasks.get(taskKey("A1", "F17-P2", "manual_review"))).toEqual(other);
    expect(tasks.get(taskKey("A2", "F17-P2", "review_discharge"))).toBeUndefined();
  });
});

describe("selection", () => {
  it("opens on the first relative the preview routes", () => {
    expect(defaultPersonId(workbench(), "F17-P1")).toBe("F17-P2");
  });

  it("falls back to a relative when nothing is routed", () => {
    const empty = workbench();
    empty.preview = null;
    expect(defaultPersonId(empty, "F17-P1")).toBe("F17-P2");
  });

  it("names the recorded version the stored text is", () => {
    expect(currentVersionId(workbench().versions, "Amendment to R1.")).toBe(
      "as-issued",
    );
    expect(currentVersionId(workbench().versions, "something else")).toBeNull();
  });
});

describe("quote segments", () => {
  const text = "Alpha beta gamma delta.";

  it("returns the whole text when no quote survived", () => {
    expect(splitQuotes(text, [])).toEqual([{ text, quote: null }]);
  });

  it("cuts the text at each verified span", () => {
    const segments = splitQuotes(text, [
      { start: 6, end: 10, quote: "beta", locator: "paragraph 1", claims: ["test_result"] },
    ]);

    expect(segments.map((segment) => segment.text)).toEqual([
      "Alpha ",
      "beta",
      " gamma delta.",
    ]);
    expect(segments[1].quote?.claims).toEqual(["test_result"]);
  });

  it("drops an overlapping span instead of nesting one mark in another", () => {
    const segments = splitQuotes(text, [
      { start: 0, end: 10, quote: "Alpha beta", locator: "paragraph 1", claims: [] },
      { start: 6, end: 16, quote: "beta gamma", locator: "paragraph 1", claims: [] },
    ]);

    expect(segments.filter((segment) => segment.quote !== null)).toHaveLength(1);
    expect(segments.map((segment) => segment.text).join("")).toBe(text);
  });

  it("ignores a span past the end of the stored text", () => {
    const segments = splitQuotes(text, [
      { start: 0, end: 400, quote: "too long", locator: "paragraph 1", claims: [] },
    ]);

    expect(segments).toEqual([{ text, quote: null }]);
  });
});
