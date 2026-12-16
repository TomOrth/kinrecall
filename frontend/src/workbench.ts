/**
 * The workbench's derived view of one family.
 *
 * One piece of state has one owner: the server owns routes, classifications
 * and recorded decisions, and this module owns only the joins and the layout.
 * Nothing here decides whether a relative appears; it reads the answer the
 * preview already carries and puts it next to the record a counselor opens.
 */

import type {
  Amendment,
  AmendmentMeta,
  RecordVersion,
  DocumentMeta,
  FamilyRoster,
  Person,
  PersonReview,
  Preview,
  ReviewTask,
  Route,
} from "./api";

export type Workbench = {
  familyId: string;
  roster: FamilyRoster;
  documents: DocumentMeta[];
  amendments: AmendmentMeta[];
  amendment: Amendment | null;
  versions: RecordVersion[];
  preview: Preview | null;
  tasks: ReviewTask[];
};

export type Selection = {
  personId: string | null;
  recordId: string | null;
};

export type TreeNode = {
  person: Person;
  generation: number;
  /** Position across the row, 0 to 1, so the viewbox scales the drawing. */
  slot: number;
  route: Route | null;
  isSource: boolean;
};

export type TreeEdge = {
  parentId: string;
  childId: string;
};

export type TreeLayout = {
  nodes: TreeNode[];
  edges: TreeEdge[];
  generations: number;
};

export type TimelineEntry = {
  recordId: string;
  documentType: string;
  recordDate: string;
  label: string;
  cited: boolean;
  isAmendment: boolean;
  /** Who the record belongs to, so a cited report from the source case reads as such. */
  ownerId: string | null;
};

/** What a counselor reads next to each route. Never clinical advice. */
export const ROUTE_LABELS: Record<Route, string> = {
  review_discharge: "Review prior discharge",
  reconcile_active: "Reconcile existing care",
  missing_evidence: "Request evidence",
  manual_review: "Manual review",
};

export const ROUTE_SHORT_LABELS: Record<Route, string> = {
  review_discharge: "Review discharge",
  reconcile_active: "Reconcile care",
  missing_evidence: "Request evidence",
  manual_review: "Manual review",
};

export const DOCUMENT_TYPE_LABELS: Record<string, string> = {
  lab_report: "Lab report",
  test_result: "Test result",
  discharge_letter: "Discharge letter",
  clinic_note: "Clinic note",
  letter: "Letter",
  amendment: "Amendment",
};

export function personById(roster: FamilyRoster): Map<string, Person> {
  return new Map(roster.people.map((person) => [person.personId, person]));
}

export function documentById(
  documents: DocumentMeta[],
): Map<string, DocumentMeta> {
  return new Map(documents.map((document) => [document.documentId, document]));
}

/**
 * The person who holds the report the amendment names.
 *
 * Derived from the stored document list, so the source case is identified by
 * the record the lab revised rather than by a name or a position in the tree.
 */
export function sourcePersonId(
  documents: DocumentMeta[],
  amendment: AmendmentMeta | null,
): string | null {
  if (amendment === null || amendment.namesReportId === null) return null;
  return (
    documents.find(
      (document) => document.documentId === amendment.namesReportId,
    )?.personId ?? null
  );
}

export function currentReviews(preview: Preview | null): PersonReview[] {
  return (preview?.reviews ?? []).filter((review) => !review.historical);
}

export function historicalReviews(preview: Preview | null): PersonReview[] {
  return (preview?.reviews ?? []).filter((review) => review.historical);
}

export function reviewByPerson(preview: Preview | null): Map<string, PersonReview> {
  return new Map(
    currentReviews(preview).map((review) => [review.personId, review]),
  );
}

/** One person's current recommendation, or their kept assignment if none. */
export function reviewForPerson(
  preview: Preview | null,
  personId: string | null,
): PersonReview | undefined {
  if (personId === null) return undefined;
  const reviews = preview?.reviews ?? [];
  return (
    reviews.find(
      (review) => review.personId === personId && !review.historical,
    ) ??
    reviews.find((review) => review.personId === personId)
  );
}

export function taskKey(
  amendmentId: string,
  personId: string,
  reviewType: Route,
): string {
  return `${amendmentId}\u0000${personId}\u0000${reviewType}`;
}

export function taskByKey(tasks: ReviewTask[]): Map<string, ReviewTask> {
  return new Map(
    tasks.map((task) => [
      taskKey(task.amendmentId, task.personId, task.reviewType),
      task,
    ]),
  );
}

/**
 * Generations and slots for one family, from the roster's explicit edges.
 *
 * A person with no recorded parent is generation 0. A cycle cannot make the
 * drawing recurse forever, so a person already on the current path counts as
 * generation 0 rather than a stack overflow.
 */
export function treeLayout(
  roster: FamilyRoster,
  routes: Map<string, PersonReview>,
  sourceId: string | null,
): TreeLayout {
  const parents = new Map<string, string[]>();
  for (const link of roster.links) {
    if (link.relationship !== "child_of") continue;
    const listed = parents.get(link.personId) ?? [];
    listed.push(link.relativePersonId);
    parents.set(link.personId, listed);
  }

  const generation = new Map<string, number>();
  const visiting = new Set<string>();
  const depth = (personId: string): number => {
    const known = generation.get(personId);
    if (known !== undefined) return known;
    if (visiting.has(personId)) return 0;
    visiting.add(personId);
    const listed = parents.get(personId) ?? [];
    const value = listed.length
      ? 1 + Math.max(...listed.map((parentId) => depth(parentId)))
      : 0;
    visiting.delete(personId);
    generation.set(personId, value);
    return value;
  };

  const rows = new Map<number, Person[]>();
  for (const person of roster.people) {
    const row = depth(person.personId);
    rows.set(row, [...(rows.get(row) ?? []), person]);
  }

  const nodes: TreeNode[] = [];
  for (const [row, people] of [...rows.entries()].sort((a, b) => a[0] - b[0])) {
    const ordered = [...people].sort((a, b) =>
      a.personId.localeCompare(b.personId),
    );
    ordered.forEach((person, index) => {
      nodes.push({
        person,
        generation: row,
        // Half a column of margin at each end, so a node never overhangs.
        slot: (index + 0.5) / ordered.length,
        route: routes.get(person.personId)?.route ?? null,
        isSource: person.personId === sourceId,
      });
    });
  }

  const edges: TreeEdge[] = roster.links
    .filter((link) => link.relationship === "child_of")
    .map((link) => ({ parentId: link.relativePersonId, childId: link.personId }));

  return {
    nodes,
    edges,
    generations: Math.max(0, ...generation.values()) + 1,
  };
}

/**
 * One relative's records in date order, then the amendment under review.
 *
 * A cited record from another person is listed too, because a route can cite
 * the source case's report. Leaving it out would break the chronology the
 * route rests on, which is the one thing a counselor checks first.
 */
export function timelineFor(
  documents: DocumentMeta[],
  personId: string | null,
  amendment: AmendmentMeta | null,
  review: PersonReview | undefined,
): TimelineEntry[] {
  const cited = new Set(review?.citations ?? []);
  const entries: TimelineEntry[] = documents
    .filter(
      (document) =>
        document.personId === personId || cited.has(document.documentId),
    )
    .sort((a, b) => a.documentDate.localeCompare(b.documentDate))
    .map((document) => ({
      recordId: document.documentId,
      documentType: document.documentType,
      recordDate: document.documentDate,
      label: DOCUMENT_TYPE_LABELS[document.documentType] ?? document.documentType,
      cited: cited.has(document.documentId),
      isAmendment: false,
      ownerId: document.personId,
    }));
  if (amendment !== null) {
    entries.push({
      recordId: amendment.amendmentId,
      documentType: "amendment",
      recordDate: amendment.documentDate,
      label: `Amendment ${amendment.amendmentId}`,
      cited: cited.has(amendment.amendmentId),
      isAmendment: true,
      ownerId: null,
    });
  }
  return entries;
}

/** Which recorded version the stored amendment text currently is. */
export function currentVersionId(
  versions: RecordVersion[],
  text: string | null,
): string | null {
  if (text === null) return null;
  return (
    versions.find((version) => version.text === text)?.versionId ?? null
  );
}

/** The relative the workbench opens on: the first one the preview routes. */
export function defaultPersonId(
  workbench: Workbench,
  sourceId: string | null,
): string | null {
  const routed =
    currentReviews(workbench.preview)[0]?.personId ??
    workbench.preview?.reviews[0]?.personId;
  if (routed !== undefined) return routed;
  return (
    workbench.roster.people.find((person) => person.personId !== sourceId)
      ?.personId ?? null
  );
}
