import type { Person, ReviewTask } from "../api";
import { ROUTE_LABELS } from "../workbench";

type Props = {
  tasks: ReviewTask[];
  people: Map<string, Person>;
  busy: boolean;
  onReload: () => void;
};

function when(value: string): string {
  return value.replace("T", " ").replace(/\..*$/, " UTC");
}

/**
 * The decisions already recorded for this family.
 *
 * A task is durable: it keeps who decided, what they decided, when, and a
 * frozen copy of the sources they were shown. Re-reading this list is what
 * proves a decision survived a reload and a replacement amendment.
 */
export function ReviewHistory({ tasks, people, busy, onReload }: Props) {
  return (
    <section className="history" aria-labelledby="history-heading">
      <header className="pane__header">
        <h2 id="history-heading">Recorded decisions</h2>
        <button
          type="button"
          className="link"
          onClick={onReload}
          disabled={busy}
        >
          Reload
        </button>
      </header>
      {tasks.length === 0 && (
        <p className="empty" data-testid="no-decisions">
          Nothing recorded yet. A preview writes nothing until a counselor
          decides.
        </p>
      )}
      <ul className="tasks">
        {tasks.map((task) => (
          <li key={task.taskId}>
            <article className="task" data-testid={`task-${task.personId}`}>
              <header className="task__header">
                <strong>
                  {people.get(task.personId)?.displayName ?? task.personId}
                </strong>
                <span className="chip chip--quiet">
                  {ROUTE_LABELS[task.reviewType]}
                </span>
                <span className="chip" data-testid="task-decision">
                  {task.decision}
                </span>
              </header>
              <p className="task__meta">
                Owner <strong>{task.owner}</strong> · reviewer {task.reviewer} ·{" "}
                {when(task.updatedAt)}
              </p>
              <p className="task__sources">
                Sources{" "}
                {task.sourceRefs.map((reference) => (
                  <span key={reference} className="mono citation citation--static">
                    {reference}
                  </span>
                ))}
              </p>
              <ol className="task__history">
                {task.history.map((entry) => (
                  <li key={`${entry.taskId}-${entry.recordedAt}`}>
                    {entry.action === "assigned" ? "Assigned" : "Replaced"} by{" "}
                    {entry.reviewer} · decision {entry.decision} ·{" "}
                    {when(entry.recordedAt)}
                    {entry.supersededAt !== null && (
                      <span className="task__superseded">
                        {" "}
                        · superseded {when(entry.supersededAt)}
                      </span>
                    )}
                  </li>
                ))}
              </ol>
              {task.evidence.length > 0 && (
                <details className="task__evidence">
                  <summary>
                    Frozen evidence ({task.evidence.length}{" "}
                    {task.evidence.length === 1 ? "record" : "records"})
                  </summary>
                  <ul>
                    {task.evidence.map((snapshot) => (
                      <li key={`${snapshot.kind}-${snapshot.documentId}`}>
                        <span className="mono">{snapshot.documentId}</span> ·{" "}
                        {snapshot.recordDate} — “{snapshot.quote}”
                      </li>
                    ))}
                  </ul>
                </details>
              )}
            </article>
          </li>
        ))}
      </ul>
    </section>
  );
}
