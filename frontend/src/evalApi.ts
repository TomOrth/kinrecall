/**
 * The evaluation report endpoint, as the Evaluation view reads it.
 *
 * Kept apart from the workbench API so each module parses one response shape.
 */

import { request } from "./http";
import {
  asArray,
  asBoolean,
  asNullableNumber,
  asNullableString,
  asNumber,
  asRecord,
  asString,
  asStringArray,
  invalid,
} from "./parse";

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
  evidenceSupplied: number | null;
  citedIds: number | null;
  invalidRows: number | null;
  invalidIds: number | null;
  crossFamilyIds: number | null;
  crossFamilyPredictions: number | null;
  routedReviews: number | null;
  duplicateTasks: number | null;
  latencySamples: number | null;
  latencyMedianMs: EvalMeasure;
  latencyMaxMs: EvalMeasure;
  promptTokens: EvalMeasure;
  completionTokens: EvalMeasure;
  totalTokens: EvalMeasure;
  costUsd: EvalMeasure;
  latencyMeasure: string;
};

export type EvalSplitOperational = {
  split: string;
  qualifyingCases: number;
  routedReviews: number;
  duplicateTasks: number;
  uploadToPreviewMedianMs: EvalMeasure;
  uploadToPreviewMaxMs: EvalMeasure;
  crossFamilyIds: Record<string, number>;
  crossFamilyPredictions: Record<string, number>;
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
  operational: EvalSplitOperational[];
};

function asOptionalNullableNumber(
  source: Record<string, unknown>,
  key: string,
  what: string,
) {
  if (source[key] === undefined) return null;
  return asNullableNumber(source, key, what);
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

function asNumberRecord(
  value: unknown,
  what: string,
): Record<string, number> {
  const source = asRecord(value, what);
  const result: Record<string, number> = {};
  for (const [key, entry] of Object.entries(source)) {
    if (typeof entry !== "number") invalid(what);
    result[key] = entry;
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
    evidenceSupplied: asOptionalNullableNumber(source, "evidence_supplied", what),
    citedIds: asOptionalNullableNumber(source, "cited_ids", what),
    invalidRows: asOptionalNullableNumber(source, "invalid_rows", what),
    invalidIds: asOptionalNullableNumber(source, "invalid_ids", what),
    crossFamilyIds: asOptionalNullableNumber(source, "cross_family_ids", what),
    crossFamilyPredictions: asOptionalNullableNumber(
      source,
      "cross_family_predictions",
      what,
    ),
    routedReviews: asOptionalNullableNumber(source, "routed_reviews", what),
    duplicateTasks: asOptionalNullableNumber(source, "duplicate_tasks", what),
    latencySamples: asNullableNumber(source, "latency_samples", what),
    latencyMedianMs: asMeasure(source.latency_median_ms, what),
    latencyMaxMs: asMeasure(source.latency_max_ms, what),
    promptTokens: asMeasure(source.prompt_tokens, what),
    completionTokens: asMeasure(source.completion_tokens, what),
    totalTokens: asMeasure(source.total_tokens, what),
    costUsd: asMeasure(source.cost_usd, what),
    latencyMeasure:
      source.latency_measure === undefined
        ? "upload_to_preview"
        : asString(source, "latency_measure", what),
  };
}

function parseEvalOperational(value: unknown): EvalSplitOperational {
  const source = asRecord(value, "split operational counts");
  const what = "split operational counts";
  return {
    split: asString(source, "split", what),
    qualifyingCases: asNumber(source, "qualifying_cases", what),
    routedReviews: asNumber(source, "routed_reviews", what),
    duplicateTasks: asNumber(source, "duplicate_tasks", what),
    uploadToPreviewMedianMs: asMeasure(
      source.upload_to_preview_median_ms,
      what,
    ),
    uploadToPreviewMaxMs: asMeasure(source.upload_to_preview_max_ms, what),
    crossFamilyIds: asNumberRecord(source.cross_family_ids, what),
    crossFamilyPredictions: asNumberRecord(
      source.cross_family_predictions,
      what,
    ),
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
    operational:
      source.operational === undefined
        ? []
        : asArray(source.operational, "evaluation report", parseEvalOperational),
  };
}

export async function fetchEvaluationReport(): Promise<EvaluationReport> {
  return parseEvaluationReport(await request("/api/eval/report"));
}
