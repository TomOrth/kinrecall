import { useState } from "react";

import type {
  AssignmentBody,
  Person,
  PersonReview,
  Preview,
  ReviewDecision,
  ReviewTask,
} from "../api";
import { IssueList } from "./IssueList";
import { DECISIONS } from "../api";
import { ROUTE_LABELS, taskKey } from "../workbench";

const DECISION_LABELS: Record<ReviewDecision, string> = {
  assign: "Assign to owner",
  dismiss: "Dismiss",
  defer: "Defer to specialist",
};

/** What a recorded decision reads as on the card. */
function taskSummary(decision: ReviewDecision, owner: string): string {
  if (decision === "assign") return `Assigned to ${owner}`;
  if (decision === "defer") return "Deferred to a specialist";
  return "Dismissed";
}

type Props = {
  preview: Preview | null;
  people: Map<string, Person>;
  tasks: Map<string, ReviewTask>;
  amendmentId: string | null;
  busy: boolean;
  selectedPersonId: string | null;
  onSelectPerson: (personId: string) => void;
  onOpenRecord: (recordId: string) => void;
  onAssign: (body: AssignmentBody) => void;
};

/**
 * Why each relative is on the worklist, and the one write a counselor makes.
 *
 * Every card is one server route: the sentence is the record's own, the
 * citations are stored documents, and the assignment form records a human
 * decision. Nothing here classifies a finding or writes a message.
 */
export function Worklist({
  preview,
  people,
  tasks,
  amendmentId,
  busy,
  selectedPersonId,
  onSelectPerson,
  onOpenRecord,
  onAssign,
}: Props) {
  const [assigning, setAssigning] = useState<string | null>(null);
  const reviews = preview?.reviews ?? [];
  // One pass splits current from historical, and a Set keeps the header's
  // count of distinct relatives.
  const current: PersonReview[] = [];
  const historical: PersonReview[] = [];
  for (const review of reviews) {
    (review.historical ? historical : current).push(review);
  }
  const peopleCount = new Set(reviews.map((review) => review.personId)).size;

  const renderReview = (review: PersonReview) => {
    const key = `${review.personId}-${review.route}`;
    const person = people.get(review.personId);
    const task =
      amendmentId === null
        ? undefined
        : tasks.get(taskKey(amendmentId, review.personId, review.route));
    const open = assigning === key;
    return (
      <li key={key}>
        <article
          className="review"
          data-route={review.route}
          data-historical={review.historical ? "true" : "false"}
          data-testid={`review-${key}`}
          data-selected={
            review.personId === selectedPersonId ? "true" : "false"
          }
        >
          <header className="review__header">
            <button
              type="button"
              className="review__name"
              onClick={() => onSelectPerson(review.personId)}
            >
              {person?.displayName ?? review.personId}
            </button>
            <span className="chip" data-testid="route-label">
              {ROUTE_LABELS[review.route]}
            </span>
          </header>
          <p className="review__reason" data-testid="review-reason">
            {review.reason}
          </p>
          {review.issues && review.issues.length > 0 && (
            <IssueList
              issues={review.issues}
              title="Extraction notes"
              testId={`review-issues-${key}`}
            />
          )}
          <div className="review__citations">
            <span className="section-label">Sources</span>
            {review.citations.map((citation) => (
              <button
                key={citation}
                type="button"
                className="citation"
                onClick={() => onOpenRecord(citation)}
              >
                {citation}
              </button>
            ))}
          </div>
          <footer className="review__footer">
            {task !== undefined && (
              <p className="review__task" data-testid="review-task">
                {taskSummary(task.decision, task.owner)}
              </p>
            )}
            {!open && (
              <button
                type="button"
                className={task === undefined ? "button button--small" : "link"}
                onClick={() => setAssigning(key)}
                disabled={amendmentId === null}
              >
                {task === undefined ? "Assign review" : "Change decision"}
              </button>
            )}
          </footer>
          {open && amendmentId !== null && (
            <AssignmentForm
              formId={`assign-${key}`}
              defaultReviewer={task?.reviewer ?? "Demo counselor"}
              defaultOwner={task?.owner ?? "Inherited heart service"}
              defaultDecision={task?.decision ?? "assign"}
              busy={busy}
              onSubmit={(values) => {
                onAssign({
                  amendmentId,
                  personId: review.personId,
                  reviewType: review.route,
                  ...values,
                });
                setAssigning(null);
              }}
              onCancel={() => setAssigning(null)}
            />
          )}
        </article>
      </li>
    );
  };

  return (
    <section className="worklist" aria-labelledby="worklist-heading">
      <header className="pane__header">
        <h2 id="worklist-heading">Worklist</h2>
        <span className="chip chip--quiet" data-testid="worklist-count">
          {peopleCount} {peopleCount === 1 ? "relative" : "relatives"}
        </span>
      </header>

      {preview === null && (
        <p className="empty">No amendment is under review in this family.</p>
      )}

      {preview !== null &&
        preview.gate?.status === "outside_trigger" &&
        reviews.length === 0 && (
          <p className="empty" data-testid="no-match">
            No relative is on the worklist for this input. The gate stopped
            before any relative's record was read.
          </p>
        )}

      {preview !== null &&
        preview.gate?.status === "outside_trigger" &&
        reviews.length > 0 && (
          <p className="empty" data-testid="kept-assignments">
            The gate stopped for this input. The review below was assigned
            under an earlier one and stays open.
          </p>
        )}

      {preview !== null && preview.gate === null && (
        <p className="empty" data-testid="no-gate">
          The amendment produced no verdict, so no relative was read.
        </p>
      )}

      {current.length > 0 && (
        <ul className="reviews">{current.map(renderReview)}</ul>
      )}

      {historical.length > 0 && (
        <section
          className="worklist__historical"
          data-testid="historical-assignments"
          aria-labelledby="historical-heading"
        >
          <header className="pane__header">
            <h3 id="historical-heading">Earlier assignments</h3>
            <span className="chip chip--quiet">Kept open</span>
          </header>
          <p className="empty">
            Assigned under an earlier input and kept visible next to the
            current recommendation.
          </p>
          <ul className="reviews">{historical.map(renderReview)}</ul>
        </section>
      )}
    </section>
  );
}

type FormProps = {
  formId: string;
  defaultReviewer: string;
  defaultOwner: string;
  defaultDecision: ReviewDecision;
  busy: boolean;
  onSubmit: (values: {
    reviewer: string;
    owner: string;
    decision: ReviewDecision;
  }) => void;
  onCancel: () => void;
};

function AssignmentForm({
  formId,
  defaultReviewer,
  defaultOwner,
  defaultDecision,
  busy,
  onSubmit,
  onCancel,
}: FormProps) {
  const ownerId = `${formId}-owner`;
  const reviewerId = `${formId}-reviewer`;
  const decisionId = `${formId}-decision`;
  return (
    <form
      className="assign"
      aria-label="Record a decision"
      onSubmit={(event) => {
        event.preventDefault();
        const data = new FormData(event.currentTarget);
        onSubmit({
          reviewer: String(data.get("reviewer") ?? "").trim(),
          owner: String(data.get("owner") ?? "").trim(),
          decision: String(data.get("decision") ?? "assign") as ReviewDecision,
        });
      }}
    >
      <div className="assign__fields">
      <label className="field" htmlFor={reviewerId}>
        <span>Reviewer</span>
        <input
          id={reviewerId}
          name="reviewer"
          defaultValue={defaultReviewer}
          required
        />
      </label>
      <label className="field" htmlFor={ownerId}>
        <span>Owner</span>
        <input id={ownerId} name="owner" defaultValue={defaultOwner} required />
      </label>
      <label className="field" htmlFor={decisionId}>
        <span>Decision</span>
        <select id={decisionId} name="decision" defaultValue={defaultDecision}>
          {DECISIONS.map((decision) => (
            <option key={decision} value={decision}>
              {DECISION_LABELS[decision]}
            </option>
          ))}
        </select>
      </label>
      </div>
      <div className="assign__actions">
        <button type="button" className="link" onClick={onCancel}>
          Cancel
        </button>
        <button type="submit" className="button button--small" disabled={busy}>
          Record decision
        </button>
      </div>
    </form>
  );
}
