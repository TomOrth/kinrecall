import type {
  Amendment,
  AmendmentGate,
  DocumentMeta,
  GateReason,
} from "../api";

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
  gate: AmendmentGate | null;
  amendment: Amendment | null;
  sourceDocument: DocumentMeta | null;
  onOpenRecord: (recordId: string) => void;
};

/**
 * The one thing that changed, stated at the size it deserves.
 *
 * The premise of the whole tool is a single sentence: this finding meant one
 * thing, and now it means another. So it gets the top of the page and the
 * largest type on it, with the old wording struck through and the new wording
 * marked the way the app marks evidence. Everything under it stays quiet.
 */
export function ChangeBand({
  gate,
  amendment,
  sourceDocument,
  onOpenRecord,
}: Props) {
  if (gate === null || amendment === null) return null;
  const oldWord = gate.reportClassification;
  const newWord = gate.amendmentRevisedClassification;
  // An input that could not be read states no wording, but its verdict still
  // has to be visible, so the band keeps the verdict and drops the terms.
  const hasWording =
    oldWord !== null ||
    newWord !== null ||
    gate.reportFinding !== null ||
    gate.amendmentFinding !== null;

  const qualifies = gate.status === "qualifies";
  return (
    <section
      className="change"
      data-status={gate.status}
      data-terms={hasWording ? "true" : "false"}
      aria-labelledby="change-heading"
      data-testid="change-band"
    >
      {hasWording && (
        <div className="change__terms" data-testid="change-terms">
        <h2 id="change-heading" className="change__label">
          Classification change
        </h2>
        <div className="change__row">
          <button
            type="button"
            className="change__term change__term--old"
            onClick={() =>
              sourceDocument && onOpenRecord(sourceDocument.documentId)
            }
            disabled={sourceDocument === null}
          >
            <span className="change__finding">
              {gate.reportFinding ?? "no finding"}
            </span>
            <span className="change__word">{oldWord ?? "not stated"}</span>
            <span className="change__source">
              {sourceDocument?.documentId ?? "report"} ·{" "}
              {sourceDocument?.documentDate ?? "undated"}
            </span>
          </button>

          <svg
            className="change__arrow"
            viewBox="0 0 24 24"
            width="32"
            height="32"
            aria-hidden="true"
          >
            <path
              d="M3 12h16M13 5.5 19.5 12 13 18.5"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.5"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>

          <button
            type="button"
            className="change__term change__term--new"
            onClick={() => onOpenRecord(amendment.amendmentId)}
          >
            <span className="change__finding">
              {gate.amendmentFinding ?? "no finding"}
            </span>
            <span className="change__word">{newWord ?? "not stated"}</span>
            <span className="change__source">
              {amendment.amendmentId} · {amendment.documentDate}
            </span>
          </button>
        </div>
        </div>
      )}

      <div
        className={`change__verdict change__verdict--${qualifies ? "go" : "stop"}`}
        data-testid="gate-verdict"
        data-status={gate.status}
      >
        <p className="change__status">
          {qualifies ? "Triggers family review" : "No review triggered"}
        </p>
        {gate.reason !== null ? (
          <p className="change__reason">
            <strong data-testid="gate-reason">
              {REASON_LABELS[gate.reason] ?? gate.reason}
            </strong>
            {gate.detail !== null && (
              <span className="change__detail">{gate.detail}</span>
            )}
          </p>
        ) : (
          <p className="change__reason">
            One review per relative whose stored record makes a claim about the
            amended finding.
          </p>
        )}
      </div>
    </section>
  );
}
