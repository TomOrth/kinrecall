import { useState } from "react";

import type {
  Amendment,
  AmendmentVersion,
  DocumentMeta,
  ExtractionIssue,
  GateReason,
  AmendmentGate,
} from "../api";
import { currentVersionId } from "../workbench";

const REASON_LABELS: Record<GateReason, string> = {
  finding_mismatch: "Different finding",
  report_mismatch: "Report not in this family",
  no_downgrade: "Not a downgrade",
  multiple_causal_findings: "Second causal finding",
  laboratory_mismatch: "Another laboratory",
  laboratory_missing: "Laboratory unknown",
  additional_findings_unknown: "Further findings unsettled",
  classification_mismatch: "Classification disagrees",
  chronology_mismatch: "Dated before the report",
  conflicting_identity: "Report reference disagrees",
  unsupported_evidence: "Report reference unproven",
  incomplete_extraction: "Amendment not read",
};

type Props = {
  amendment: Amendment | null;
  versions: AmendmentVersion[];
  gate: AmendmentGate | null;
  issues: ExtractionIssue[];
  sourceDocument: DocumentMeta | null;
  busy: boolean;
  onReplaceText: (text: string) => void;
  onOpenRecord: (recordId: string) => void;
};

/**
 * The amendment under review, its verdict, and the input a counselor can drop
 * in. The verdict is the server's: this pane shows it and never re-derives it.
 */
export function AmendmentPane({
  amendment,
  versions,
  gate,
  issues,
  sourceDocument,
  busy,
  onReplaceText,
  onOpenRecord,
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
  const qualifies = gate?.status === "qualifies";

  return (
    <section className="pane" aria-labelledby="amendment-heading">
      <header className="pane__header">
        <h2 id="amendment-heading">Amendment</h2>
        <span className="chip chip--quiet" data-testid="amendment-status">
          {amendment.status}
        </span>
      </header>

      <div className="record-meta">
        <span className="mono">{amendment.amendmentId}</span>
        <span>{amendment.documentDate}</span>
        <span className="mono">{amendment.laboratoryId ?? "no laboratory"}</span>
      </div>

      {gate !== null && (
        <div
          className={`verdict verdict--${qualifies ? "qualifies" : "stopped"}`}
          data-testid="gate-verdict"
          data-status={gate.status}
        >
          <p className="verdict__title">
            {qualifies ? "Triggers family review" : "No review triggered"}
          </p>
          {gate.reason !== null && (
            <p className="verdict__reason">
              <strong data-testid="gate-reason">
                {REASON_LABELS[gate.reason] ?? gate.reason}
              </strong>
              {gate.detail !== null && <span> — {gate.detail}</span>}
            </p>
          )}
          {qualifies && (
            <p className="verdict__note">
              One review per relative whose stored record makes a claim about
              the amended finding.
            </p>
          )}
        </div>
      )}

      {gate !== null &&
        (gate.reportClassification !== null ||
          gate.amendmentRevisedClassification !== null) && (
          <div className="wording" data-testid="wording">
            <button
              type="button"
              className="wording__side wording__side--old"
              onClick={() => sourceDocument && onOpenRecord(sourceDocument.documentId)}
              disabled={sourceDocument === null}
            >
              <span className="wording__label">
                Old wording
                <span className="wording__source">
                  {sourceDocument?.documentId ?? "report"} ·{" "}
                  {gate.reportFinding ?? "no finding"} ·{" "}
                  {sourceDocument?.documentDate ?? "undated"}
                </span>
              </span>
              <span className="wording__value">
                {gate.reportClassification ?? "not stated"}
              </span>
            </button>
            <span className="wording__arrow" aria-hidden="true">
              →
            </span>
            <button
              type="button"
              className="wording__side wording__side--new"
              onClick={() => onOpenRecord(amendment.amendmentId)}
            >
              <span className="wording__label">
                New wording
                <span className="wording__source">
                  {amendment.amendmentId} · {gate.amendmentFinding ?? "no finding"}{" "}
                  · {amendment.documentDate}
                </span>
              </span>
              <span className="wording__value">
                {gate.amendmentRevisedClassification ?? "not stated"}
              </span>
            </button>
          </div>
        )}

      {issues.length > 0 && (
        <div className="issues" data-testid="amendment-issues">
          <p className="issues__title">Input not read as a typed event</p>
          <ul>
            {issues.map((issue) => (
              <li key={`${issue.recordId}-${issue.code}-${issue.field ?? ""}`}>
                <code>{issue.code}</code> {issue.detail}
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="versions">
        <p className="section-label">Recorded wordings</p>
        {versions.length === 0 && (
          <p className="empty">
            No recorded wording for this amendment, so the text below is the
            only input.
          </p>
        )}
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
      </div>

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
    </section>
  );
}
