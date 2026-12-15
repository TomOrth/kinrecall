import type { Person } from "../api";
import type { TimelineEntry } from "../workbench";

type Props = {
  person: Person | null;
  people: Map<string, Person>;
  entries: TimelineEntry[];
  selectedRecordId: string | null;
  onOpenRecord: (recordId: string) => void;
};

/**
 * One relative's records in date order, then the amendment under review.
 *
 * The chronology is the reason a route exists: a discharge can only have
 * relied on a classification that came before the amendment. A cited entry is
 * one the route read, so a counselor can open each link in turn.
 */
export function Timeline({
  person,
  people,
  entries,
  selectedRecordId,
  onOpenRecord,
}: Props) {
  return (
    <section className="timeline-block" aria-labelledby="timeline-heading">
      <header className="pane__header">
        <h2 id="timeline-heading">
          Timeline
          {person !== null && <span className="pane__subject">{person.displayName}</span>}
        </h2>
      </header>
      {entries.length === 0 && (
        <p className="empty">This relative has no stored records.</p>
      )}
      <ol className="timeline">
        {entries.map((entry) => (
          <li
            key={entry.recordId}
            className={[
              "timeline__item",
              entry.cited ? "timeline__item--cited" : "",
              entry.isAmendment ? "timeline__item--amendment" : "",
            ]
              .filter(Boolean)
              .join(" ")}
          >
            <button
              type="button"
              className="timeline__button"
              aria-current={
                entry.recordId === selectedRecordId ? "true" : undefined
              }
              onClick={() => onOpenRecord(entry.recordId)}
            >
              <span className="timeline__date">{entry.recordDate}</span>
              <span className="timeline__label">
                {entry.label}
                {entry.ownerId !== null &&
                  entry.ownerId !== person?.personId && (
                    <span className="timeline__owner">
                      {" "}
                      · {people.get(entry.ownerId)?.displayName ?? entry.ownerId}
                    </span>
                  )}
              </span>
              <span className="timeline__tail">
                {entry.cited && <span className="timeline__flag">cited</span>}
                <span className="timeline__id mono">{entry.recordId}</span>
              </span>
            </button>
          </li>
        ))}
      </ol>
    </section>
  );
}
