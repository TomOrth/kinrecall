import { useState } from "react";

import type {
  AssignmentBody,
  Person,
  Preview,
  ReviewDecision,
  ReviewTask,
} from "../api";
import { DECISIONS } from "../api";
import { ROUTE_LABELS } from "../workbench";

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

  return (
    <section className="worklist" aria-labelledby="worklist-heading">
      <header className="pane__header">
        <h2 id="worklist-heading">Worklist</h2>
        <span className="chip chip--quiet" data-testid="worklist-count">
          {reviews.length} {reviews.length === 1 ? "relative" : "relatives"}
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

      <ul className="reviews">
        {reviews.map((review) => {
          const person = people.get(review.personId);
          const task = tasks.get(review.personId);
          const open = assigning === review.personId;
          return (
            <li key={`${review.personId}-${review.route}`}>
              <article
                className="review"
                data-route={review.route}
                data-testid={`review-${review.personId}-${review.route}`}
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
                  {task === undefined ? (
                    <button
                      type="button"
                      className="button button--small"
                      onClick={() =>
                        setAssigning(open ? null : review.personId)
                      }
                      disabled={amendmentId === null}
                    >
                      {open ? "Cancel" : "Assign review"}
                    </button>
                  ) : (
                    <>
                      <p className="review__task" data-testid="review-task">
                        {taskSummary(task.decision, task.owner)}
                      </p>
                      <button
                        type="button"
                        className="link"
                        onClick={() =>
                          setAssigning(open ? null : review.personId)
                        }
                        disabled={amendmentId === null}
                      >
                        {open ? "Cancel" : "Change decision"}
                      </button>
                    </>
                  )}
                </footer>
                {open && amendmentId !== null && (
                  <AssignmentForm
                    formId={`assign-${review.personId}`}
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
                  />
                )}
              </article>
            </li>
          );
        })}
      </ul>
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
};

function AssignmentForm({
  formId,
  defaultReviewer,
  defaultOwner,
  defaultDecision,
  busy,
  onSubmit,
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
      <button type="submit" className="button button--small" disabled={busy}>
        Record decision
      </button>
    </form>
  );
}
