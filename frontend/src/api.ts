/**
 * The KinRecall API, as the workbench reads it.
 *
 * Every response is parsed into a typed value, so a body the app cannot
 * understand becomes one error instead of a half-rendered pane. The shapes
 * mirror `backend/app/schemas.py`, `app/access.py`, `app/routes.py` and
 * `app/tasks.py`. Nothing here decides a route or a classification: the
 * server does, and this module only carries the answer.
 */

export type HealthResponse = {
  status: "ok" | "degraded";
  service: string;
  version: string;
  database: "ok" | "error";
};

export type Person = {
  personId: string;
  familyId: string;
  displayName: string;
};

export type RosterLink = {
  personId: string;
  relativePersonId: string;
  relationship: string;
};

export type FamilyRoster = {
  familyId: string;
  people: Person[];
  links: RosterLink[];
};

export type FamilySummary = {
  familyId: string;
};

export type DocumentType =
  | "lab_report"
  | "test_result"
  | "discharge_letter"
  | "clinic_note"
  | "letter"
  | "amendment";

export type DocumentMeta = {
  documentId: string;
  familyId: string;
  personId: string;
  documentType: DocumentType;
  documentDate: string;
  sourceLocation: string;
  laboratoryId: string | null;
};

export type AmendmentMeta = {
  amendmentId: string;
  familyId: string;
  namesReportId: string | null;
  status: "staged" | "uploaded";
  documentDate: string;
  sourceLocation: string;
  laboratoryId: string | null;
};

export type Amendment = AmendmentMeta & { originalText: string };

export type RecordVersion = {
  versionId: string;
  label: string;
  detail: string;
  text: string;
};

export const ROUTES = [
  "review_discharge",
  "reconcile_active",
  "missing_evidence",
  "manual_review",
] as const;

export type Route = (typeof ROUTES)[number];

export const DECISIONS = ["assign", "dismiss", "defer"] as const;

export type ReviewDecision = (typeof DECISIONS)[number];

export type GateReason =
  | "finding_mismatch"
  | "report_mismatch"
  | "no_downgrade"
  | "multiple_causal_findings"
  | "laboratory_mismatch"
  | "laboratory_missing"
  | "additional_findings_unknown"
  | "classification_mismatch"
  | "chronology_mismatch"
  | "conflicting_identity"
  | "unsupported_evidence"
  | "incomplete_extraction";

const GATE_REASONS = [
  "finding_mismatch",
  "report_mismatch",
  "no_downgrade",
  "multiple_causal_findings",
  "laboratory_mismatch",
  "laboratory_missing",
  "additional_findings_unknown",
  "classification_mismatch",
  "chronology_mismatch",
  "conflicting_identity",
  "unsupported_evidence",
  "incomplete_extraction",
] as const satisfies readonly GateReason[];

export type AmendmentGate = {
  amendmentId: string;
  status: "qualifies" | "outside_trigger";
  reason: GateReason | null;
  detail: string | null;
  amendmentFinding: string | null;
  reportFinding: string | null;
  amendmentPreviousClassification: string | null;
  amendmentRevisedClassification: string | null;
  reportClassification: string | null;
  amendmentLaboratory: string | null;
  reportLaboratory: string | null;
};

export type ExtractionIssue = {
  code: string;
  recordId: string;
  field: string | null;
  detail: string;
};

export type PersonReview = {
  personId: string;
  route: Route;
  reason: string;
  citations: string[];
  taskId: string | null;
  /** A stored assignment the current input no longer routes. */
  historical: boolean;
};

export type Preview = {
  amendmentId: string;
  familyId: string;
  gate: AmendmentGate | null;
  reviews: PersonReview[];
  issues: ExtractionIssue[];
};

export type EvidenceQuote = {
  start: number;
  end: number;
  quote: string;
  claims: string[];
};

export type RecordEvidence = {
  recordId: string;
  recordKind: "report" | "amendment";
  documentType: DocumentType;
  recordDate: string;
  personId: string | null;
  laboratoryId: string | null;
  text: string;
  quotes: EvidenceQuote[];
  issues: ExtractionIssue[];
};

export type EvidenceSnapshot = {
  documentId: string;
  quote: string;
  recordDate: string;
  kind: "report" | "amendment";
};

export type DecisionRecord = {
  taskId: string;
  action: "assigned" | "replaced";
  reviewer: string;
  owner: string;
  decision: ReviewDecision;
  sourceRefs: string[];
  evidence: EvidenceSnapshot[];
  recordedAt: string;
  supersededAt: string | null;
};

export type ReviewTask = {
  taskId: string;
  familyId: string;
  amendmentId: string;
  personId: string;
  reviewType: Route;
  owner: string;
  reviewer: string;
  decision: ReviewDecision;
  sourceRefs: string[];
  evidence: EvidenceSnapshot[];
  createdAt: string;
  updatedAt: string;
  history: DecisionRecord[];
};

/** One refusal or failure from the API, with the code the server named. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;

  constructor(status: number, code: string, detail: string) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

function invalid(what: string): never {
  throw new ApiError(0, "invalid_response", `invalid ${what} response`);
}

function asRecord(value: unknown, what: string): Record<string, unknown> {
  if (typeof value !== "object" || value === null || Array.isArray(value)) {
    invalid(what);
  }
  return value as Record<string, unknown>;
}

function asString(source: Record<string, unknown>, key: string, what: string) {
  const value = source[key];
  if (typeof value !== "string") invalid(what);
  return value;
}

function asNullableString(
  source: Record<string, unknown>,
  key: string,
  what: string,
) {
  const value = source[key];
  if (value === null || value === undefined) return null;
  if (typeof value !== "string") invalid(what);
  return value;
}

function asArray<T>(
  value: unknown,
  what: string,
  parse: (item: unknown, what: string) => T,
): T[] {
  if (!Array.isArray(value)) invalid(what);
  return value.map((item) => parse(item, what));
}

function asStringArray(value: unknown, what: string): string[] {
  if (!Array.isArray(value) || value.some((item) => typeof item !== "string")) {
    invalid(what);
  }
  return value as string[];
}

function asOneOf<T extends string>(
  value: unknown,
  allowed: readonly T[],
  what: string,
): T {
  if (typeof value !== "string" || !allowed.includes(value as T)) invalid(what);
  return value as T;
}

const DOCUMENT_TYPES = [
  "lab_report",
  "test_result",
  "discharge_letter",
  "clinic_note",
  "letter",
  "amendment",
] as const satisfies readonly DocumentType[];

export function parseHealth(value: unknown): HealthResponse {
  const source = asRecord(value, "health");
  return {
    status: asOneOf(source.status, ["ok", "degraded"] as const, "health"),
    service: asString(source, "service", "health"),
    version: asString(source, "version", "health"),
    database: asOneOf(source.database, ["ok", "error"] as const, "health"),
  };
}

function parsePerson(value: unknown): Person {
  const source = asRecord(value, "person");
  return {
    personId: asString(source, "person_id", "person"),
    familyId: asString(source, "family_id", "person"),
    displayName: asString(source, "display_name", "person"),
  };
}

function parseRosterLink(value: unknown): RosterLink {
  const source = asRecord(value, "roster link");
  return {
    personId: asString(source, "person_id", "roster link"),
    relativePersonId: asString(source, "relative_person_id", "roster link"),
    relationship: asString(source, "relationship", "roster link"),
  };
}

export function parseRoster(value: unknown): FamilyRoster {
  const source = asRecord(value, "roster");
  return {
    familyId: asString(source, "family_id", "roster"),
    people: asArray(source.people, "roster", parsePerson),
    links: asArray(source.links, "roster", parseRosterLink),
  };
}

function parseFamilySummary(value: unknown): FamilySummary {
  const source = asRecord(value, "family");
  return { familyId: asString(source, "family_id", "family") };
}

export function parseFamilies(value: unknown): FamilySummary[] {
  return asArray(value, "families", parseFamilySummary);
}

function parseDocumentMeta(value: unknown): DocumentMeta {
  const source = asRecord(value, "document");
  return {
    documentId: asString(source, "document_id", "document"),
    familyId: asString(source, "family_id", "document"),
    personId: asString(source, "person_id", "document"),
    documentType: asOneOf(source.document_type, DOCUMENT_TYPES, "document"),
    documentDate: asString(source, "document_date", "document"),
    sourceLocation: asString(source, "source_location", "document"),
    laboratoryId: asNullableString(source, "laboratory_id", "document"),
  };
}

export function parseDocuments(value: unknown): DocumentMeta[] {
  return asArray(value, "documents", parseDocumentMeta);
}

function parseAmendmentMeta(value: unknown): AmendmentMeta {
  const source = asRecord(value, "amendment");
  return {
    amendmentId: asString(source, "amendment_id", "amendment"),
    familyId: asString(source, "family_id", "amendment"),
    namesReportId: asNullableString(source, "names_report_id", "amendment"),
    status: asOneOf(source.status, ["staged", "uploaded"] as const, "amendment"),
    documentDate: asString(source, "document_date", "amendment"),
    sourceLocation: asString(source, "source_location", "amendment"),
    laboratoryId: asNullableString(source, "laboratory_id", "amendment"),
  };
}

export function parseAmendment(value: unknown): Amendment {
  const source = asRecord(value, "amendment");
  return {
    ...parseAmendmentMeta(source),
    originalText: asString(source, "original_text", "amendment"),
  };
}

export function parseAmendments(value: unknown): AmendmentMeta[] {
  return asArray(value, "amendments", parseAmendmentMeta);
}

function parseVersion(value: unknown): RecordVersion {
  const source = asRecord(value, "amendment version");
  return {
    versionId: asString(source, "version_id", "amendment version"),
    label: asString(source, "label", "amendment version"),
    detail: asString(source, "detail", "amendment version"),
    text: asString(source, "text", "amendment version"),
  };
}

export function parseVersions(value: unknown): RecordVersion[] {
  return asArray(value, "amendment versions", parseVersion);
}

function parseIssue(value: unknown): ExtractionIssue {
  const source = asRecord(value, "extraction issue");
  return {
    code: asString(source, "code", "extraction issue"),
    recordId: asString(source, "record_id", "extraction issue"),
    field: asNullableString(source, "field", "extraction issue"),
    detail: asString(source, "detail", "extraction issue"),
  };
}

function parseGate(value: unknown): AmendmentGate {
  const source = asRecord(value, "gate");
  return {
    amendmentId: asString(source, "amendment_id", "gate"),
    status: asOneOf(
      source.status,
      ["qualifies", "outside_trigger"] as const,
      "gate",
    ),
    reason:
      source.reason === null || source.reason === undefined
        ? null
        : asOneOf(source.reason, GATE_REASONS, "gate"),
    detail: asNullableString(source, "detail", "gate"),
    amendmentFinding: asNullableString(source, "amendment_finding", "gate"),
    reportFinding: asNullableString(source, "report_finding", "gate"),
    amendmentPreviousClassification: asNullableString(
      source,
      "amendment_previous_classification",
      "gate",
    ),
    amendmentRevisedClassification: asNullableString(
      source,
      "amendment_revised_classification",
      "gate",
    ),
    reportClassification: asNullableString(
      source,
      "report_classification",
      "gate",
    ),
    amendmentLaboratory: asNullableString(source, "amendment_laboratory", "gate"),
    reportLaboratory: asNullableString(source, "report_laboratory", "gate"),
  };
}

function parseReview(value: unknown): PersonReview {
  const source = asRecord(value, "review");
  const historical = source.historical;
  if (historical !== undefined && typeof historical !== "boolean") {
    invalid("review");
  }
  return {
    personId: asString(source, "person_id", "review"),
    route: asOneOf(source.route, ROUTES, "review"),
    reason: asString(source, "reason", "review"),
    citations: asStringArray(source.citations, "review"),
    taskId: asNullableString(source, "task_id", "review"),
    historical: historical ?? false,
  };
}

export function parsePreview(value: unknown): Preview {
  const source = asRecord(value, "preview");
  return {
    amendmentId: asString(source, "amendment_id", "preview"),
    familyId: asString(source, "family_id", "preview"),
    gate: source.gate === null || source.gate === undefined
      ? null
      : parseGate(source.gate),
    reviews: asArray(source.reviews, "preview", parseReview),
    issues: asArray(source.issues ?? [], "preview", parseIssue),
  };
}

function parseQuote(value: unknown): EvidenceQuote {
  const source = asRecord(value, "evidence quote");
  if (typeof source.start !== "number" || typeof source.end !== "number") {
    invalid("evidence quote");
  }
  return {
    start: source.start,
    end: source.end,
    quote: asString(source, "quote", "evidence quote"),
    claims: asStringArray(source.claims, "evidence quote"),
  };
}

export function parseEvidence(value: unknown): RecordEvidence {
  const source = asRecord(value, "evidence");
  return {
    recordId: asString(source, "record_id", "evidence"),
    recordKind: asOneOf(
      source.record_kind,
      ["report", "amendment"] as const,
      "evidence",
    ),
    documentType: asOneOf(source.document_type, DOCUMENT_TYPES, "evidence"),
    recordDate: asString(source, "record_date", "evidence"),
    personId: asNullableString(source, "person_id", "evidence"),
    laboratoryId: asNullableString(source, "laboratory_id", "evidence"),
    text: asString(source, "text", "evidence"),
    quotes: asArray(source.quotes, "evidence", parseQuote),
    issues: asArray(source.issues ?? [], "evidence", parseIssue),
  };
}

function parseSnapshot(value: unknown): EvidenceSnapshot {
  const source = asRecord(value, "evidence snapshot");
  const reference = asRecord(source.reference, "evidence snapshot");
  return {
    documentId: asString(reference, "document_id", "evidence snapshot"),
    quote: asString(reference, "quote", "evidence snapshot"),
    recordDate: asString(source, "record_date", "evidence snapshot"),
    kind: asOneOf(
      source.kind,
      ["report", "amendment"] as const,
      "evidence snapshot",
    ),
  };
}

function parseDecisionRecord(value: unknown): DecisionRecord {
  const source = asRecord(value, "decision");
  return {
    taskId: asString(source, "task_id", "decision"),
    action: asOneOf(source.action, ["assigned", "replaced"] as const, "decision"),
    reviewer: asString(source, "reviewer", "decision"),
    owner: asString(source, "owner", "decision"),
    decision: asOneOf(source.decision, DECISIONS, "decision"),
    sourceRefs: asStringArray(source.source_refs, "decision"),
    evidence: asArray(source.evidence, "decision", parseSnapshot),
    recordedAt: asString(source, "recorded_at", "decision"),
    supersededAt: asNullableString(source, "superseded_at", "decision"),
  };
}

function parseTask(value: unknown): ReviewTask {
  const source = asRecord(value, "task");
  return {
    taskId: asString(source, "task_id", "task"),
    familyId: asString(source, "family_id", "task"),
    amendmentId: asString(source, "amendment_id", "task"),
    personId: asString(source, "person_id", "task"),
    reviewType: asOneOf(source.review_type, ROUTES, "task"),
    owner: asString(source, "owner", "task"),
    reviewer: asString(source, "reviewer", "task"),
    decision: asOneOf(source.decision, DECISIONS, "task"),
    sourceRefs: asStringArray(source.source_refs, "task"),
    evidence: asArray(source.evidence, "task", parseSnapshot),
    createdAt: asString(source, "created_at", "task"),
    updatedAt: asString(source, "updated_at", "task"),
    history: asArray(source.history, "task", parseDecisionRecord),
  };
}

export function parseTasks(value: unknown): ReviewTask[] {
  return asArray(value, "tasks", parseTask);
}

async function request(
  path: string,
  init?: RequestInit,
): Promise<unknown> {
  const response = await fetch(path, init);
  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    body = null;
  }
  if (!response.ok) {
    const failure = body === null ? null : asRecord(body, "error");
    throw new ApiError(
      response.status,
      failure === null ? "http_error" : String(failure.code ?? "http_error"),
      failure === null
        ? `the API answered ${response.status}`
        : String(failure.detail ?? "the API refused the request"),
    );
  }
  if (body === null) invalid("json");
  return body;
}

export type EvalMeasure = {
  value: number | null;
  reason: string | null;
};

export type EvalMethodInfo = {
  key: string;
  label: string;
  description: string;
};

export type EvalSplitInfo = {
  name: string;
  label: string;
  runs: number;
  families: number;
  decisions: number;
  provenance: string;
  freshHoldout: boolean;
  flags: string[];
  note: string;
};

export type EvalMethodResult = {
  method: string;
  split: string;
  available: boolean;
  unavailableReason: string | null;
  decisions: number | null;
  correct: number | null;
  tp: number | null;
  fp: number | null;
  fn: number | null;
  precision: number | null;
  recall: number | null;
  errors: number | null;
  errorDetails: string[];
  flags: string[];
  latencySamples: number | null;
  latencyMedianMs: EvalMeasure;
  latencyMaxMs: EvalMeasure;
  promptTokens: EvalMeasure;
  completionTokens: EvalMeasure;
  totalTokens: EvalMeasure;
  costUsd: EvalMeasure;
};

export type EvalPairedCaseRoute = {
  personId: string;
  gold: string;
  predictions: Record<string, string | null>;
};

export type EvalPairedCase = {
  caseId: string;
  amendmentText: string;
  routes: EvalPairedCaseRoute[];
};

export type EvalPairedChange = {
  left: string;
  right: string;
  familyId: string;
  split: string;
  cases: EvalPairedCase[];
};

export type EvalFailureDocument = {
  docId: string;
  personId: string;
  date: string;
  kind: string;
  text: string;
};

export type EvalFailureCase = {
  caseId: string;
  split: string;
  familyId: string;
  indexPerson: string;
  relatives: string[];
  amendmentText: string;
  documents: EvalFailureDocument[];
};

export type EvalFailure = {
  split: string;
  caseId: string;
  personId: string;
  goldRoute: string;
  predictions: Record<string, string | null>;
  evidence: Record<string, string[]>;
  errors: Record<string, string | null>;
};

export type EvaluationReport = {
  notice: string;
  modelName: string | null;
  modelSettings: string[];
  methods: EvalMethodInfo[];
  splits: EvalSplitInfo[];
  results: EvalMethodResult[];
  paired: EvalPairedChange[];
  failureCases: EvalFailureCase[];
  failures: EvalFailure[];
};

function asNumber(source: Record<string, unknown>, key: string, what: string) {
  const value = source[key];
  if (typeof value !== "number") invalid(what);
  return value;
}

function asNullableNumber(
  source: Record<string, unknown>,
  key: string,
  what: string,
) {
  const value = source[key];
  if (value === null || value === undefined) return null;
  if (typeof value !== "number") invalid(what);
  return value;
}

function asBoolean(source: Record<string, unknown>, key: string, what: string) {
  const value = source[key];
  if (typeof value !== "boolean") invalid(what);
  return value;
}

function asMeasure(value: unknown, what: string): EvalMeasure {
  const source = asRecord(value, what);
  return {
    value: asNullableNumber(source, "value", what),
    reason: asNullableString(source, "reason", what),
  };
}

function asNullableStringRecord(
  value: unknown,
  what: string,
): Record<string, string | null> {
  const source = asRecord(value, what);
  const result: Record<string, string | null> = {};
  for (const [key, entry] of Object.entries(source)) {
    if (entry !== null && typeof entry !== "string") invalid(what);
    result[key] = entry as string | null;
  }
  return result;
}

function asStringArrayRecord(
  value: unknown,
  what: string,
): Record<string, string[]> {
  const source = asRecord(value, what);
  const result: Record<string, string[]> = {};
  for (const [key, entry] of Object.entries(source)) {
    result[key] = asStringArray(entry, what);
  }
  return result;
}

function parseEvalMethod(value: unknown): EvalMethodInfo {
  const source = asRecord(value, "evaluation method");
  return {
    key: asString(source, "key", "evaluation method"),
    label: asString(source, "label", "evaluation method"),
    description: asString(source, "description", "evaluation method"),
  };
}

function parseEvalSplit(value: unknown): EvalSplitInfo {
  const source = asRecord(value, "evaluation split");
  return {
    name: asString(source, "name", "evaluation split"),
    label: asString(source, "label", "evaluation split"),
    runs: asNumber(source, "runs", "evaluation split"),
    families: asNumber(source, "families", "evaluation split"),
    decisions: asNumber(source, "decisions", "evaluation split"),
    provenance: asString(source, "provenance", "evaluation split"),
    freshHoldout: asBoolean(source, "fresh_holdout", "evaluation split"),
    flags: asStringArray(source.flags, "evaluation split"),
    note: asString(source, "note", "evaluation split"),
  };
}

function parseEvalResult(value: unknown): EvalMethodResult {
  const source = asRecord(value, "evaluation result");
  const what = "evaluation result";
  return {
    method: asString(source, "method", what),
    split: asString(source, "split", what),
    available: asBoolean(source, "available", what),
    unavailableReason: asNullableString(source, "unavailable_reason", what),
    decisions: asNullableNumber(source, "decisions", what),
    correct: asNullableNumber(source, "correct", what),
    tp: asNullableNumber(source, "tp", what),
    fp: asNullableNumber(source, "fp", what),
    fn: asNullableNumber(source, "fn", what),
    precision: asNullableNumber(source, "precision", what),
    recall: asNullableNumber(source, "recall", what),
    errors: asNullableNumber(source, "errors", what),
    errorDetails: asStringArray(source.error_details, what),
    flags: asStringArray(source.flags, what),
    latencySamples: asNullableNumber(source, "latency_samples", what),
    latencyMedianMs: asMeasure(source.latency_median_ms, what),
    latencyMaxMs: asMeasure(source.latency_max_ms, what),
    promptTokens: asMeasure(source.prompt_tokens, what),
    completionTokens: asMeasure(source.completion_tokens, what),
    totalTokens: asMeasure(source.total_tokens, what),
    costUsd: asMeasure(source.cost_usd, what),
  };
}

function parseEvalPairedRoute(value: unknown): EvalPairedCaseRoute {
  const source = asRecord(value, "paired route");
  return {
    personId: asString(source, "person_id", "paired route"),
    gold: asString(source, "gold", "paired route"),
    predictions: asNullableStringRecord(source.predictions, "paired route"),
  };
}

function parseEvalPairedCase(value: unknown): EvalPairedCase {
  const source = asRecord(value, "paired case");
  return {
    caseId: asString(source, "case_id", "paired case"),
    amendmentText: asString(source, "amendment_text", "paired case"),
    routes: asArray(source.routes, "paired case", parseEvalPairedRoute),
  };
}

function parseEvalPairedChange(value: unknown): EvalPairedChange {
  const source = asRecord(value, "paired change");
  return {
    left: asString(source, "left", "paired change"),
    right: asString(source, "right", "paired change"),
    familyId: asString(source, "family_id", "paired change"),
    split: asString(source, "split", "paired change"),
    cases: asArray(source.cases, "paired change", parseEvalPairedCase),
  };
}

function parseEvalFailureDocument(value: unknown): EvalFailureDocument {
  const source = asRecord(value, "failure document");
  return {
    docId: asString(source, "doc_id", "failure document"),
    personId: asString(source, "person_id", "failure document"),
    date: asString(source, "date", "failure document"),
    kind: asString(source, "kind", "failure document"),
    text: asString(source, "text", "failure document"),
  };
}

function parseEvalFailureCase(value: unknown): EvalFailureCase {
  const source = asRecord(value, "failure case");
  return {
    caseId: asString(source, "case_id", "failure case"),
    split: asString(source, "split", "failure case"),
    familyId: asString(source, "family_id", "failure case"),
    indexPerson: asString(source, "index_person", "failure case"),
    relatives: asStringArray(source.relatives, "failure case"),
    amendmentText: asString(source, "amendment_text", "failure case"),
    documents: asArray(source.documents, "failure case", parseEvalFailureDocument),
  };
}

function parseEvalFailure(value: unknown): EvalFailure {
  const source = asRecord(value, "failure");
  return {
    split: asString(source, "split", "failure"),
    caseId: asString(source, "case_id", "failure"),
    personId: asString(source, "person_id", "failure"),
    goldRoute: asString(source, "gold_route", "failure"),
    predictions: asNullableStringRecord(source.predictions, "failure"),
    evidence: asStringArrayRecord(source.evidence, "failure"),
    errors: asNullableStringRecord(source.errors, "failure"),
  };
}

export function parseEvaluationReport(value: unknown): EvaluationReport {
  const source = asRecord(value, "evaluation report");
  return {
    notice: asString(source, "notice", "evaluation report"),
    modelName: asNullableString(source, "model_name", "evaluation report"),
    modelSettings: asStringArray(source.model_settings, "evaluation report"),
    methods: asArray(source.methods, "evaluation report", parseEvalMethod),
    splits: asArray(source.splits, "evaluation report", parseEvalSplit),
    results: asArray(source.results, "evaluation report", parseEvalResult),
    paired: asArray(source.paired, "evaluation report", parseEvalPairedChange),
    failureCases: asArray(
      source.failure_cases,
      "evaluation report",
      parseEvalFailureCase,
    ),
    failures: asArray(source.failures, "evaluation report", parseEvalFailure),
  };
}

export async function fetchEvaluationReport(): Promise<EvaluationReport> {
  return parseEvaluationReport(await request("/api/eval/report"));
}

export async function fetchHealth(): Promise<HealthResponse> {
  // A degraded API answers 503 with the same body, so the status is not an
  // error here: the body is what the badge shows.
  const response = await fetch("/api/health");
  return parseHealth(await response.json());
}

export async function fetchFamilies(): Promise<FamilySummary[]> {
  return parseFamilies(await request("/api/families"));
}

export async function uploadFamilyBundle(text: string): Promise<string> {
  // The bundle states its own family, and the route path must agree with it,
  // so the family ID is read here only to address the request. The server
  // parses and validates the whole bundle.
  const familyId = readBundleFamilyId(text);
  const body = await request(`/api/families/${familyId}/import`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: text,
  });
  const source = asRecord(body, "family bundle");
  return asString(source, "family_id", "family bundle");
}

function readBundleFamilyId(text: string): string {
  let parsed: unknown;
  try {
    parsed = JSON.parse(text);
  } catch {
    throw new Error("the file is not valid JSON");
  }
  const source = asRecord(parsed, "family bundle");
  return asString(source, "family_id", "family bundle");
}

export async function fetchRoster(familyId: string): Promise<FamilyRoster> {
  return parseRoster(await request(`/api/families/${familyId}/roster`));
}

export async function fetchDocuments(familyId: string): Promise<DocumentMeta[]> {
  return parseDocuments(await request(`/api/families/${familyId}/documents`));
}

export async function fetchAmendments(
  familyId: string,
): Promise<AmendmentMeta[]> {
  return parseAmendments(await request(`/api/families/${familyId}/amendments`));
}

export async function fetchAmendment(
  familyId: string,
  amendmentId: string,
): Promise<Amendment> {
  const body = await request(`/api/families/${familyId}/amendments/${amendmentId}`);
  return parseAmendment(body);
}

export async function fetchRecordVersions(
  familyId: string,
  recordId: string,
): Promise<RecordVersion[]> {
  return parseVersions(
    await request(`/api/families/${familyId}/documents/${recordId}/versions`),
  );
}

export async function fetchVersions(
  familyId: string,
  amendmentId: string,
): Promise<RecordVersion[]> {
  return parseVersions(
    await request(`/api/families/${familyId}/amendments/${amendmentId}/versions`),
  );
}

export async function fetchPreview(
  familyId: string,
  amendmentId: string,
): Promise<Preview> {
  return parsePreview(
    await request(`/api/families/${familyId}/previews`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ amendment_id: amendmentId }),
    }),
  );
}

export async function fetchReviews(familyId: string): Promise<ReviewTask[]> {
  return parseTasks(await request(`/api/families/${familyId}/reviews`));
}

export async function fetchEvidence(
  familyId: string,
  recordId: string,
): Promise<RecordEvidence> {
  return parseEvidence(
    await request(`/api/families/${familyId}/records/${recordId}/evidence`),
  );
}

export async function replaceAmendmentText(
  familyId: string,
  amendmentId: string,
  text: string,
): Promise<Amendment> {
  return parseAmendment(
    await request(`/api/families/${familyId}/amendments/${amendmentId}/text`, {
      method: "PUT",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ text }),
    }),
  );
}

export async function replaceRecordText(
  familyId: string,
  recordId: string,
  text: string,
): Promise<void> {
  await request(`/api/families/${familyId}/documents/${recordId}/text`, {
    method: "PUT",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ text }),
  });
}

export type AssignmentBody = {
  amendmentId: string;
  personId: string;
  reviewType: Route;
  reviewer: string;
  owner: string;
  decision: ReviewDecision;
};

export async function assignReview(
  familyId: string,
  body: AssignmentBody,
): Promise<ReviewTask> {
  return parseTask(
    await request(`/api/families/${familyId}/reviews`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({
        amendment_id: body.amendmentId,
        person_id: body.personId,
        review_type: body.reviewType,
        reviewer: body.reviewer,
        owner: body.owner,
        decision: body.decision,
      }),
    }),
  );
}
