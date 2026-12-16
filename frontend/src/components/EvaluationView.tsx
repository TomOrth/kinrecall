import { useEffect, useState } from "react";

import {
  fetchEvaluationReport,
  type EvalFailure,
  type EvalFailureCase,
  type EvalMeasure,
  type EvalMethodInfo,
  type EvalMethodResult,
  type EvaluationReport,
} from "../evalApi";
import { messageOf } from "../useWorkbench";

type EvalState =
  | { kind: "loading" }
  | { kind: "unavailable"; message: string }
  | { kind: "ready"; report: EvaluationReport };

const FLAG_LABELS: Record<string, string> = {
  iteration_data: "iteration data",
  reused_after_tuning: "reused after tuning",
  reused_after_reading: "reused after reading",
  repeat_run_not_fresh_holdout: "repeat run · not a fresh holdout",
  fresh_at_pr2_freeze: "fresh at PR 2 freeze",
};

function flagLabel(flag: string): string {
  return FLAG_LABELS[flag] ?? flag.replaceAll("_", " ");
}

const LATENCY_LABELS: Record<string, string> = {
  upload_to_preview: "upload to preview",
  keyword_search: "keyword search",
  model_call: "one model call",
  unavailable: "unavailable",
};

function latencyLabel(measure: string): string {
  return LATENCY_LABELS[measure] ?? measure.replaceAll("_", " ");
}

function formatNumber(value: number): string {
  return new Intl.NumberFormat("en-US").format(value);
}

function formatCount(value: number | null): string {
  return value === null ? "unavailable" : formatNumber(value);
}

function formatMs(value: number): string {
  return value >= 1000 ? `${(value / 1000).toFixed(1)} s` : `${value.toFixed(1)} ms`;
}

function formatUsd(value: number): string {
  return value >= 0.01 ? `$${value.toFixed(4)}` : `$${value.toFixed(6)}`;
}

function MeasureText({
  measure,
  testId,
  format = formatNumber,
}: {
  measure: EvalMeasure;
  testId?: string;
  format?: (value: number) => string;
}) {
  if (measure.value === null) {
    return (
      <span
        className="eval-unavailable"
        title={measure.reason ?? undefined}
        data-testid={testId}
        data-reason={measure.reason ?? undefined}
      >
        unavailable
      </span>
    );
  }
  return (
    <span data-testid={testId} data-reason={undefined}>
      {format(measure.value)}
    </span>
  );
}

function ResultTable({
  splitName,
  results,
  methods,
}: {
  splitName: string;
  results: EvalMethodResult[];
  methods: EvalMethodInfo[];
}) {
  const labelOf = new Map(methods.map((method) => [method.key, method.label]));
  return (
    <table className="eval-table" data-testid={`results-${splitName}`}>
      <thead>
        <tr>
          <th scope="col">Method</th>
          <th scope="col">Routes correct</th>
          <th scope="col">Prior discharge TP/FP/FN</th>
          <th scope="col">Errors</th>
          <th scope="col">Evidence supplied</th>
          <th scope="col">Unsupported evidence</th>
          <th scope="col">Cross-family</th>
          <th scope="col">Duplicates</th>
          <th scope="col">Latency median / max · measure</th>
          <th scope="col">Tokens total</th>
          <th scope="col">Inference cost</th>
        </tr>
      </thead>
      <tbody>
        {results.map((result) => {
          const testId = `${result.method}-${result.split}`;
          return (
            <tr
              key={`${result.method}-${result.split}`}
              data-testid={`result-row-${testId}`}
              data-available={result.available ? "true" : "false"}
              data-flags={result.flags.join(" ")}
            >
              <th scope="row">
                {labelOf.get(result.method) ?? result.method}
                {!result.available && (
                  <span className="eval-sub" data-testid={`unavailable-${testId}`}>
                    {result.unavailableReason ?? "unavailable"}
                  </span>
                )}
              </th>
              <td>
                {result.available && result.correct !== null && result.decisions !== null
                  ? `${result.correct}/${result.decisions}`
                  : "unavailable"}
              </td>
              <td>
                {result.available
                  ? `${result.tp ?? 0}/${result.fp ?? 0}/${result.fn ?? 0}`
                  : "unavailable"}
              </td>
              <td
                data-testid={`errors-${testId}`}
                title={result.errorDetails.join(" | ") || undefined}
              >
                {result.available && result.errors !== null
                  ? result.errors
                  : "unavailable"}
              </td>
              <td data-testid={`evidence-${testId}`}>
                {result.available
                  ? `${formatCount(result.evidenceSupplied)}/${formatCount(result.decisions)}`
                  : "unavailable"}
              </td>
              <td data-testid={`unsupported-${testId}`}>
                {result.available
                  ? `${formatCount(result.invalidIds)}/${formatCount(result.citedIds)}`
                  : "unavailable"}
              </td>
              <td data-testid={`cross-family-${testId}`}>
                {result.available
                  ? `${formatCount(result.crossFamilyIds)}/${formatCount(result.citedIds)}`
                  : "unavailable"}
              </td>
              <td data-testid={`duplicates-${testId}`}>
                {result.available
                  ? `${formatCount(result.duplicateTasks)} of ${formatCount(result.routedReviews)}`
                  : "unavailable"}
              </td>
              <td data-testid={`latency-${testId}`}>
                {result.available ? (
                  <>
                    <MeasureText measure={result.latencyMedianMs} format={formatMs} />
                    {" / "}
                    <MeasureText measure={result.latencyMaxMs} format={formatMs} />
                    <span className="eval-sub">
                      {latencyLabel(result.latencyMeasure)}
                    </span>
                    {result.latencySamples !== null && (
                      <span className="eval-sub">n={result.latencySamples}</span>
                    )}
                  </>
                ) : (
                  <MeasureText measure={result.latencyMedianMs} />
                )}
              </td>
              <td data-testid={`tokens-${testId}`}>
                <MeasureText measure={result.totalTokens} />
                {result.totalTokens.value !== null && (
                  <span className="eval-sub">
                    prompt {formatNumber(result.promptTokens.value ?? 0)} · completion{" "}
                    {formatNumber(result.completionTokens.value ?? 0)}
                  </span>
                )}
              </td>
              <td data-testid={`cost-${testId}`}>
                <MeasureText measure={result.costUsd} format={formatUsd} />
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

function PairedChanges({
  report,
}: {
  report: EvaluationReport;
}) {
  return (
    <div className="eval-pairs">
      {report.paired.map((pair) => (
        <article
          key={`${pair.left}-${pair.right}`}
          className="eval-pair"
          data-testid={`pair-${pair.left}-${pair.right}`}
        >
          <h4>
            {pair.left} / {pair.right}{" "}
            <span className="mono">
              {pair.familyId} · {pair.split}
            </span>
          </h4>
          <table className="eval-table">
            <thead>
              <tr>
                <th scope="col">Case</th>
                <th scope="col">Relative</th>
                <th scope="col">Gold</th>
                {report.methods.map((method) => (
                  <th key={method.key} scope="col">
                    {method.label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {pair.cases.flatMap((item) =>
                item.routes.map((route) => (
                  <tr key={`${item.caseId}-${route.personId}`}>
                    <td className="mono">{item.caseId}</td>
                    <td className="mono">{route.personId}</td>
                    <td className="mono">{route.gold}</td>
                    {report.methods.map((method) => {
                      const predicted = route.predictions[method.key] ?? null;
                      return (
                        <td
                          key={method.key}
                          className="mono"
                          data-match={predicted === route.gold ? "true" : "false"}
                        >
                          {predicted ?? "unavailable"}
                        </td>
                      );
                    })}
                  </tr>
                )),
              )}
            </tbody>
          </table>
          <details className="eval-pair__amendments">
            <summary>Amendment texts</summary>
            {pair.cases.map((item) => (
              <p key={item.caseId}>
                <span className="mono">{item.caseId}</span> {item.amendmentText}
              </p>
            ))}
          </details>
        </article>
      ))}
    </div>
  );
}

function FailureDetails({
  failure,
  failureCase,
  methods,
}: {
  failure: EvalFailure;
  failureCase: EvalFailureCase | undefined;
  methods: EvalMethodInfo[];
}) {
  return (
    <div className="eval-failure__body">
      <p className="eval-note">
        Gold <span className="mono">{failure.goldRoute}</span>
      </p>
      <ul className="eval-failure__methods">
        {methods.map((method) => {
          const predicted = failure.predictions[method.key] ?? null;
          const evidence = failure.evidence[method.key] ?? [];
          const error = failure.errors[method.key] ?? null;
          return (
            <li key={method.key}>
              <strong>{method.label}:</strong>{" "}
              <span className="mono">{predicted ?? "unavailable"}</span>
              {evidence.length > 0 && (
                <span className="mono"> · evidence {evidence.join(", ")}</span>
              )}
              {error !== null && (
                <span className="eval-unavailable" data-testid={`failure-error-${failure.caseId}-${failure.personId}-${method.key}`}>
                  {" "}
                  · error: {error}
                </span>
              )}
            </li>
          );
        })}
      </ul>
      {failureCase !== undefined && (
        <>
          <p className="eval-failure__amendment">
            <span className="section-label">Amendment</span>{" "}
            {failureCase.amendmentText}
          </p>
          <ul className="eval-failure__documents">
            {failureCase.documents.map((document) => (
              <li key={document.docId}>
                <span className="mono">{document.docId}</span>{" "}
                <span className="eval-sub">
                  {document.personId} · {document.date} · {document.kind}
                </span>
                <p>{document.text}</p>
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}

export function EvaluationView() {
  const [state, setState] = useState<EvalState>({ kind: "loading" });

  useEffect(() => {
    let active = true;
    fetchEvaluationReport()
      .then((report) => {
        if (active) setState({ kind: "ready", report });
      })
      .catch((failure: unknown) => {
        if (active) setState({ kind: "unavailable", message: messageOf(failure) });
      });
    return () => {
      active = false;
    };
  }, []);

  if (state.kind === "loading") {
    return (
      <p className="banner" data-testid="evaluation-loading">
        Loading the evaluation report
      </p>
    );
  }

  if (state.kind === "unavailable") {
    return (
      <p className="banner banner--error" data-testid="evaluation-unavailable">
        {state.message}
      </p>
    );
  }

  const report = state.report;
  const caseByKey = new Map(
    report.failureCases.map((item) => [`${item.split}:${item.caseId}`, item]),
  );

  return (
    <main className="eval" aria-labelledby="eval-heading">
      <header className="eval__header">
        <div>
          <h2 id="eval-heading">Evaluation</h2>
          <p className="eval__lede">
            Keyword search, the KinRecall workflow and one model call on the
            same family-scoped records.
          </p>
        </div>
        {report.modelName !== null && (
          <p className="eval__model" data-testid="eval-model">
            <span className="section-label">Single model call</span>{" "}
            <span className="mono">{report.modelName}</span>
            {report.modelSettings.length > 0 && (
              <span className="eval-sub">{report.modelSettings.join(" · ")}</span>
            )}
          </p>
        )}
      </header>

      <p className="eval__notice">{report.notice}</p>

      <section className="eval__section" aria-labelledby="eval-splits-heading">
        <h3 id="eval-splits-heading">Splits and provenance</h3>
        <ul className="eval-splits">
          {report.splits.map((split) => (
            <li
              key={split.name}
              data-testid={`split-${split.name}`}
              data-provenance={split.provenance}
            >
              <div className="eval-splits__head">
                <strong>{split.label}</strong>
                <span className="mono">
                  {split.runs} runs · {split.families} families ·{" "}
                  {split.decisions} decisions
                </span>
                {split.flags.map((flag) => (
                  <span
                    key={flag}
                    className="chip chip--quiet"
                    data-testid={`split-flag-${split.name}-${flag}`}
                  >
                    {flagLabel(flag)}
                  </span>
                ))}
              </div>
              <p className="eval-note">{split.note}</p>
            </li>
          ))}
        </ul>
      </section>

      <section
        className="eval__section"
        aria-labelledby="eval-operational-heading"
      >
        <h3 id="eval-operational-heading">Operational counts</h3>
        <p className="eval-note">
          Raw counts per split: duplicate tasks from replaying every routed
          review, cross-family citation counts per method, and upload-to-preview
          latency (loading the case into SQLite plus the first preview).
        </p>
        <table className="eval-table">
          <thead>
            <tr>
              <th scope="col">Split</th>
              <th scope="col">Qualifying runs</th>
              <th scope="col">Routed reviews</th>
              <th scope="col">Duplicate tasks</th>
              <th scope="col">Upload to preview median / max</th>
              <th scope="col">Cross-family IDs / predictions</th>
            </tr>
          </thead>
          <tbody>
            {report.operational.map((entry) => (
              <tr key={entry.split} data-testid={`operational-${entry.split}`}>
                <th scope="row">{entry.split}</th>
                <td>{entry.qualifyingCases}</td>
                <td>{entry.routedReviews}</td>
                <td>{entry.duplicateTasks}</td>
                <td>
                  <MeasureText
                    measure={entry.uploadToPreviewMedianMs}
                    format={formatMs}
                  />
                  {" / "}
                  <MeasureText
                    measure={entry.uploadToPreviewMaxMs}
                    format={formatMs}
                  />
                </td>
                <td>
                  {Object.entries(entry.crossFamilyIds).map(([method, count]) => (
                    <span key={method} className="eval-sub">
                      {method} {count}/
                      {entry.crossFamilyPredictions[method] ?? 0}
                    </span>
                  ))}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section className="eval__section" aria-labelledby="eval-methods-heading">
        <h3 id="eval-methods-heading">Methods</h3>
        <ul className="eval-method-list">
          {report.methods.map((method) => (
            <li key={method.key}>
              <strong>{method.label}.</strong> {method.description}
            </li>
          ))}
        </ul>
        {report.splits.map((split) => (
          <div key={split.name} className="eval__split-results">
            <h4>{split.label}</h4>
            <ResultTable
              splitName={split.name}
              results={report.results.filter((result) => result.split === split.name)}
              methods={report.methods}
            />
          </div>
        ))}
      </section>

      <section className="eval__section" aria-labelledby="eval-paired-heading">
        <h3 id="eval-paired-heading">Paired changes</h3>
        <PairedChanges report={report} />
      </section>

      <section className="eval__section" aria-labelledby="eval-failures-heading">
        <h3 id="eval-failures-heading">Inspectable failures</h3>
        <p className="eval-note">
          {report.failures.length} decisions missed or errored by at least one
          method. Open one to read the amendment, the case documents and each
          method's evidence.
        </p>
        <ul className="eval-failures">
          {report.failures.map((failure) => {
            const failureCase = caseByKey.get(`${failure.split}:${failure.caseId}`);
            return (
              <li key={`${failure.split}-${failure.caseId}-${failure.personId}`}>
                <details
                  data-testid={`failure-${failure.split}-${failure.caseId}-${failure.personId}`}
                >
                  <summary>
                    <span className="mono">
                      {failure.split} · {failure.caseId}/{failure.personId}
                    </span>{" "}
                    <span className="eval-sub">
                      gold {failure.goldRoute}
                    </span>{" "}
                    {report.methods.map((method) => {
                      const predicted = failure.predictions[method.key] ?? null;
                      const matched = predicted === failure.goldRoute;
                      return (
                        <span
                          key={method.key}
                          className="eval-failure__prediction"
                          data-match={matched ? "true" : "false"}
                        >
                          {method.key} {predicted ?? "unavailable"}
                        </span>
                      );
                    })}
                  </summary>
                  <FailureDetails
                    failure={failure}
                    failureCase={failureCase}
                    methods={report.methods}
                  />
                </details>
              </li>
            );
          })}
        </ul>
      </section>
    </main>
  );
}
