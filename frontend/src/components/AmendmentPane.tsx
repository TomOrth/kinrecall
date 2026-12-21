import { useState } from "react";

import type {
  Amendment,
  AmendmentMeta,
  ExtractionIssue,
  RecordVersion,
} from "../api";
import { currentVersionId } from "../workbench";
import { IssueList } from "./IssueList";

type Props = {
  amendment: Amendment | null;
  amendments: AmendmentMeta[];
  versions: RecordVersion[];
  issues: ExtractionIssue[];
  unread: boolean;
  busy: boolean;
  onSelectAmendment: (amendmentId: string) => void;
  onReplaceText: (text: string) => void;
};

/**
 * The amendment letter and the input a counselor can drop in.
 *
 * The verdict and the classification change live in the band above the panes,
 * so this pane is the letter itself and nothing that repeats it.
 */
export function AmendmentPane({
  amendment,
  amendments,
  versions,
  issues,
  unread,
  busy,
  onSelectAmendment,
  onReplaceText,
}: Props) {
  const [pasting, setPasting] = useState(false);

  if (amendment === null) {
    return (
      <section className="pane" aria-labelledby="amendment-heading">
        <header className="pane__header">
          <h2 id="amendment-heading">Amendment</h2>
        </header>
        <p className="empty" data-testid="no-amendment">
          This family has no amendment under review. Nothing outside it is
          read, so no relative appears.
        </p>
      </section>
    );
  }

  const activeVersion = currentVersionId(versions, amendment.originalText);

  return (
    <section className="pane" aria-labelledby="amendment-heading">
      <header className="pane__header">
        <h2 id="amendment-heading">Amendment</h2>
        <span className="chip chip--quiet" data-testid="amendment-status">
          {amendment.status}
        </span>
      </header>

      {amendments.length > 1 && (
        <div className="amendment-switch" data-testid="amendment-selector">
          <p className="section-label">Amendment under review</p>
          <div className="versions__list">
            {amendments.map((entry) => (
              <button
                key={entry.amendmentId}
                type="button"
                className="version"
                aria-pressed={entry.amendmentId === amendment.amendmentId}
                disabled={busy}
                onClick={() => onSelectAmendment(entry.amendmentId)}
              >
                {entry.amendmentId}
              </button>
            ))}
          </div>
        </div>
      )}

      <div className="record-meta">
        <span className="mono">{amendment.amendmentId}</span>
        <span>{amendment.documentDate}</span>
        <span className="mono">
          {amendment.laboratoryId ?? "laboratory not recorded"}
        </span>
      </div>

      {issues.length > 0 && (
        <IssueList
          issues={issues}
          title={unread ? "Input not read as a typed event" : "Extraction notes"}
          testId="amendment-issues"
        />
      )}


      <form
        className="paste"
        onSubmit={(event) => {
          event.preventDefault();
          const data = new FormData(event.currentTarget);
          const text = String(data.get("text") ?? "");
          if (text.trim() === "") return;
          onReplaceText(text);
          setPasting(false);
        }}
      >
        <div className="paste__header">
          <p className="section-label">Amendment text</p>
          <button
            type="button"
            className="link"
            onClick={() => setPasting((open) => !open)}
          >
            {pasting ? "Cancel" : "Paste another"}
          </button>
        </div>
        {pasting ? (
          <>
            <textarea
              name="text"
              key={amendment.originalText}
              defaultValue={amendment.originalText}
              rows={7}
              aria-label="Amendment text"
            />
            <button type="submit" className="button" disabled={busy}>
              Load amendment
            </button>
          </>
        ) : (
          <p className="document document--compact" data-testid="amendment-text">
            {amendment.originalText}
          </p>
        )}
      </form>

      <div className="demo-input">
        <p className="demo-input__label">Demo input</p>
        <p className="demo-input__note">
          Replay the amendment with another recorded wording.
        </p>
        {versions.length === 0 ? (
          <p className="empty">
            No recorded wording for this amendment, so the text below is the
            only input.
          </p>
        ) : (
          <div className="versions__list">
            {versions.map((version) => (
              <button
                key={version.versionId}
                type="button"
                className="version"
                aria-pressed={activeVersion === version.versionId}
                title={version.detail}
                disabled={busy}
                onClick={() => onReplaceText(version.text)}
              >
                {version.label}
              </button>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}
