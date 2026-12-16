import { useEffect, useRef } from "react";

import type { EvidenceQuote, Person, RecordVersion } from "../api";
import { DOCUMENT_TYPE_LABELS } from "../workbench";
import type { EvidenceState } from "../useWorkbench";
import { IssueList } from "./IssueList";

type Segment = {
  text: string;
  quote: EvidenceQuote | null;
};

/**
 * One record's verbatim text, cut into the quotes extraction verified.
 *
 * Quotes arrive with character spans, so the highlight covers exactly the
 * words the document contains. Overlapping spans are dropped rather than
 * nested, because a nested mark cannot be read as one excerpt.
 */
export function splitQuotes(text: string, quotes: EvidenceQuote[]): Segment[] {
  const ordered = [...quotes].sort((a, b) => a.start - b.start);
  const segments: Segment[] = [];
  let cursor = 0;
  for (const quote of ordered) {
    if (quote.start < cursor || quote.end > text.length) continue;
    if (quote.end <= quote.start) continue;
    if (quote.start > cursor) {
      segments.push({ text: text.slice(cursor, quote.start), quote: null });
    }
    segments.push({ text: text.slice(quote.start, quote.end), quote });
    cursor = quote.end;
  }
  if (cursor < text.length) {
    segments.push({ text: text.slice(cursor), quote: null });
  }
  return segments;
}

type Props = {
  recordId: string | null;
  state: EvidenceState;
  versions: RecordVersion[];
  people: Map<string, Person>;
  busy: boolean;
  onReplaceRecord: (recordId: string, text: string) => void;
};

export function EvidencePane({
  recordId,
  state,
  versions,
  people,
  busy,
  onReplaceRecord,
}: Props) {
  const firstQuote = useRef<HTMLElement | null>(null);
  const settled = useRef(false);

  useEffect(() => {
    if (state.kind !== "ready") return;
    const element = firstQuote.current;
    // The first record is what the app opens on, so it must not move the page.
    // A later one is a citation the counselor opened, so bring it into view.
    if (!settled.current) {
      settled.current = true;
      return;
    }
    if (element !== null && typeof element.scrollIntoView === "function") {
      element.scrollIntoView({ block: "nearest" });
    }
  }, [recordId, state.kind]);

  if (recordId === null) {
    return (
      <section className="pane evidence" aria-labelledby="evidence-heading">
        <header className="pane__header">
          <h2 id="evidence-heading">Source</h2>
        </header>
        <p className="empty">
          Open a citation or a timeline entry to read the record behind it.
        </p>
      </section>
    );
  }

  const segments =
    state.kind === "ready"
      ? splitQuotes(state.evidence.text, state.evidence.quotes)
      : [];
  const firstQuoteIndex = segments.findIndex((segment) => segment.quote !== null);

  return (
    <section className="pane evidence" aria-labelledby="evidence-heading">
      <header className="pane__header">
        <h2 id="evidence-heading">Source</h2>
        <span className="mono chip chip--quiet">{recordId}</span>
      </header>

      {state.kind === "loading" && <p className="empty">Reading the record</p>}
      {state.kind === "failed" && (
        <p className="empty" data-testid="evidence-failed">
          {state.message}
        </p>
      )}

      {state.kind === "ready" && (
        <>
          <div className="record-meta">
            <span>{DOCUMENT_TYPE_LABELS[state.evidence.documentType] ?? state.evidence.documentType}</span>
            <span>{state.evidence.recordDate}</span>
            <span>
              {state.evidence.personId === null
                ? "laboratory"
                : people.get(state.evidence.personId)?.displayName ??
                  state.evidence.personId}
            </span>
            <span className="mono">
              {state.evidence.laboratoryId ?? "laboratory not recorded"}
            </span>
            <span className="mono" data-testid="source-location">
              {state.evidence.sourceLocation || "source not recorded"}
            </span>
          </div>

          <div className="document" data-testid="document-text">
            {segments.map((segment, index) =>
              segment.quote === null ? (
                <span key={`plain-${index}`}>{segment.text}</span>
              ) : (
                <mark
                  key={`quote-${segment.quote.start}`}
                  className="quote"
                  ref={
                    index === firstQuoteIndex
                      ? (element) => {
                          firstQuote.current = element;
                        }
                      : undefined
                  }
                  data-claims={segment.quote.claims.join(" ")}
                  data-locator={segment.quote.locator}
                  title={segment.quote.locator}
                  data-testid="quote"
                >
                  {segment.text}
                </mark>
              ),
            )}
          </div>

          {state.evidence.quotes.length > 0 && (
            <p className="note" data-testid="quote-locators">
              Highlighted {state.evidence.quotes
                .map((quote) => quote.locator)
                .filter((locator, index, all) => all.indexOf(locator) === index)
                .join(", ")}
            </p>
          )}

          {state.evidence.quotes.length === 0 && (
            <p className="note" data-testid="no-quotes">
              No quote survived verification for this record, so nothing is
              highlighted. The text is shown as stored.
            </p>
          )}

          {state.evidence.issues.length > 0 && (
            <IssueList
              issues={state.evidence.issues}
              title="What extraction could not prove"
              testId="evidence-issues"
            />
          )}


          <p className="note">
            Every highlight is a verbatim quote checked against the stored text.
            A quote still needs a counselor's reading of what it means.
          </p>

          {versions.length > 0 && (
            <div className="demo-input" data-testid="record-versions">
              <p className="demo-input__label">Demo input</p>
              <p className="demo-input__note">
                Replay this record with another recorded wording. The route
                follows from what the wording says.
              </p>
              <div className="versions__list">
                {versions.map((version) => (
                  <button
                    key={version.versionId}
                    type="button"
                    className="version"
                    aria-pressed={version.text === state.evidence.text}
                    title={version.detail}
                    disabled={busy}
                    onClick={() =>
                      onReplaceRecord(state.evidence.recordId, version.text)
                    }
                  >
                    {version.label}
                  </button>
                ))}
              </div>
            </div>
          )}
        </>
      )}
    </section>
  );
}
