/**
 * A recorded stand-in for the API, for the UI tests.
 *
 * The route engine, the gate and the task history live in the backend, where
 * `backend/tests` pins them. This double returns the responses the real server
 * gives for the F17 fixtures, so a UI test exercises the app's rendering and
 * its request sequence without re-implementing a clinical decision in
 * JavaScript. `frontend/e2e` runs the same flow against the real stack.
 */

import type { ReviewDecision, Route } from "../api";

const AS_ISSUED =
  "Amendment to R1. For family F17, MYBPC3 finding V17 is revised from likely " +
  "pathogenic to a variant of uncertain significance. This replaces the " +
  "classification issued 2019-03-05.";

const V18_AMENDMENT = AS_ISSUED.replaceAll("V17", "V18");

const TEXTS: Record<string, string> = {
  R1:
    "HCM panel. Our finding V17 in MYBPC3 is classified as likely pathogenic. " +
    "No second pathogenic or likely pathogenic finding was reported.",
  R2: "Targeted familial analysis for V17 was negative.",
  R3:
    "As she did not inherit familial finding V17, we have discharged her from " +
    "routine HCM surveillance.",
  R4: "Familial V17 was absent. Routine family screening ended on this basis.",
  R5:
    "He has since resumed regular HCM surveillance with our inherited heart " +
    "service.",
  R6: "Family recalls a normal test elsewhere. We have requested the original report.",
  A1: AS_ISSUED,
};

/** The two record wordings the demo can swap in, and what each one shows. */
const DECLINED_R2 = "Targeted familial analysis for V17 was declined by the patient.";
const ORTHOPEDIC_R3 =
  "As she did not inherit familial finding V17, we have discharged her from orthopedics.";
const UNEXPLAINED_R3 =
  "We have discharged her from routine HCM surveillance. No reason documented.";

const RECORD_VERSIONS: Record<string, { version_id: string; label: string; detail: string; text: string }[]> = {
  R2: [
    {
      version_id: "as-stored",
      label: "As stored · negative",
      detail: "The targeted analysis for V17 was negative.",
      text: TEXTS.R2,
    },
    {
      version_id: "declined",
      label: "Testing declined",
      detail: "No negative is stored, so the discharge contradicts it.",
      text: DECLINED_R2,
    },
  ],
  R3: [
    {
      version_id: "as-stored",
      label: "As stored · HCM discharge",
      detail: "The discharge names routine HCM surveillance.",
      text: TEXTS.R3,
    },
    {
      version_id: "orthopedics",
      label: "Orthopedics discharge",
      detail: "The discharge names another service.",
      text: ORTHOPEDIC_R3,
    },
    {
      version_id: "unexplained",
      label: "No reason documented",
      detail: "The discharge names routine HCM surveillance but no reason.",
      text: UNEXPLAINED_R3,
    },
  ],
};

const RECORDS: Record<
  string,
  {
    personId: string | null;
    documentType: string;
    recordDate: string;
    quotes: [string, string[]][];
  }
> = {
  R1: {
    personId: "F17-P1",
    documentType: "lab_report",
    recordDate: "2019-03-05",
    quotes: [
      [
        "Our finding V17 in MYBPC3 is classified as likely pathogenic.",
        ["variant_key", "classification"],
      ],
      [
        "No second pathogenic or likely pathogenic finding was reported.",
        ["additional_findings_status"],
      ],
    ],
  },
  R2: {
    personId: "F17-P2",
    documentType: "test_result",
    recordDate: "2020-07-13",
    quotes: [["Targeted familial analysis for V17 was negative.", ["variant_key", "test_result"]]],
  },
  R3: {
    personId: "F17-P2",
    documentType: "discharge_letter",
    recordDate: "2020-08-04",
    quotes: [
      [
        "As she did not inherit familial finding V17, we have discharged her from " +
          "routine HCM surveillance.",
        ["variant_key", "plan", "stated_reason"],
      ],
    ],
  },
  R4: {
    personId: "F17-P3",
    documentType: "discharge_letter",
    recordDate: "2021-02-18",
    quotes: [
      [
        "Familial V17 was absent. Routine family screening ended on this basis.",
        ["plan", "stated_reason"],
      ],
    ],
  },
  R5: {
    personId: "F17-P3",
    documentType: "clinic_note",
    recordDate: "2025-04-09",
    quotes: [
      [
        "He has since resumed regular HCM surveillance with our inherited heart service.",
        ["plan"],
      ],
    ],
  },
  R6: {
    personId: "F17-P4",
    documentType: "letter",
    recordDate: "2021-12-01",
    quotes: [
      [
        "Family recalls a normal test elsewhere. We have requested the original report.",
        ["plan"],
      ],
    ],
  },
  "R2-declined": {
    personId: "F17-P2",
    documentType: "test_result",
    recordDate: "2020-07-13",
    quotes: [
      ["Targeted familial analysis for V17 was declined by the patient.", ["variant_key", "test_result"]],
    ],
  },
  "R3-orthopedics": {
    personId: "F17-P2",
    documentType: "discharge_letter",
    recordDate: "2020-08-04",
    quotes: [
      [
        "As she did not inherit familial finding V17, we have discharged her from orthopedics.",
        ["variant_key", "plan", "stated_reason"],
      ],
    ],
  },
  "R3-unexplained": {
    personId: "F17-P2",
    documentType: "discharge_letter",
    recordDate: "2020-08-04",
    quotes: [
      [
        "We have discharged her from routine HCM surveillance.",
        ["plan"],
      ],
    ],
  },
  A1: {
    personId: null,
    documentType: "amendment",
    recordDate: "2026-12-14",
    quotes: [
      [
        "Amendment to R1. For family F17, MYBPC3 finding V17 is revised from likely " +
          "pathogenic to a variant of uncertain significance.",
        ["variant_key", "previous_classification", "revised_classification"],
      ],
    ],
  },
};

const PEOPLE = [
  { person_id: "F17-P1", family_id: "F17", display_name: "Parent" },
  { person_id: "F17-P2", family_id: "F17", display_name: "Maya" },
  { person_id: "F17-P3", family_id: "F17", display_name: "Eli" },
  { person_id: "F17-P4", family_id: "F17", display_name: "Jo" },
];

const LINKS = [
  { person_id: "F17-P2", relative_person_id: "F17-P1", relationship: "child_of" },
  { person_id: "F17-P3", relative_person_id: "F17-P1", relationship: "child_of" },
  { person_id: "F17-P4", relative_person_id: "F17-P1", relationship: "child_of" },
];

const DOCUMENTS = Object.entries(RECORDS)
  .filter(([recordId]) => recordId !== "A1")
  .map(([recordId, record]) => ({
    document_id: recordId,
    family_id: "F17",
    person_id: record.personId,
    document_type: record.documentType,
    document_date: record.recordDate,
    source_location: `seed/f17#${recordId}`,
    laboratory_id: recordId === "R1" || recordId === "R2" ? "LAB-HCM-01" : null,
  }));

const ROUTED: Record<string, { route: Route; reason: string; citations: string[] }> = {
  "F17-P2": {
    route: "review_discharge",
    reason:
      "the record states the amended finding was absent and a discharge from HCM " +
      "surveillance that rested on it, with no later plan",
    citations: ["R1", "R2", "R3", "A1"],
  },
  "F17-P3": {
    route: "reconcile_active",
    reason:
      "care already resumed after the discharge, so no request to resume care is raised",
    citations: ["R4", "R5"],
  },
  "F17-P4": {
    route: "missing_evidence",
    reason:
      "the record asks for the original report, so the test, its target and any " +
      "discharge decision are not documented",
    citations: ["R6", "A1"],
  },
};

type Task = {
  task_id: string;
  family_id: string;
  amendment_id: string;
  person_id: string;
  review_type: Route;
  owner: string;
  reviewer: string;
  decision: ReviewDecision;
  source_refs: string[];
  evidence: {
    reference: { document_id: string; quote: string; locator: string; span: null };
    kind: "report" | "amendment";
    record_date: string;
  }[];
  created_at: string;
  updated_at: string;
  history: {
    task_id: string;
    action: "assigned" | "replaced";
    reviewer: string;
    owner: string;
    decision: ReviewDecision;
    source_refs: string[];
    evidence: never[];
    recorded_at: string;
    superseded_at: string | null;
  }[];
};

export type FakeBackend = {
  fetch: typeof fetch;
  calls: { method: string; path: string; body: string | null }[];
  state: {
    amendmentText: string;
    reports: Record<string, string>;
    tasks: Task[];
    families: string[];
    bundles: Record<string, Record<string, unknown>>;
  };
  /** Hold the next matching request until the returned release is called. */
  hold: (method: string, path: string) => { release: () => void };
};

const EVAL_REPORT = {
  notice: "Local synthetic software tests. Cases are fictional.",
  model_name: "accounts/fireworks/models/test-model",
  model_settings: ["temperature=0", "reasoning_effort=low"],
  methods: [
    { key: "kinrecall", label: "KinRecall workflow", description: "Deterministic rules." },
    { key: "keyword", label: "Keyword baseline", description: 'Variant plus "negative".' },
    { key: "model", label: "Single model call", description: "One Fireworks call per case." },
  ],
  splits: [
    {
      name: "challenge",
      label: "Challenge",
      runs: 6,
      families: 4,
      decisions: 18,
      provenance: "reused_after_tuning",
      fresh_holdout: false,
      flags: ["reused_after_tuning"],
      note: "Reused after tuning; not a fresh holdout.",
    },
  ],
  results: [
    {
      method: "kinrecall",
      split: "challenge",
      available: true,
      unavailable_reason: null,
      decisions: 18,
      correct: 18,
      tp: 4,
      fp: 0,
      fn: 0,
      precision: 1.0,
      recall: 1.0,
      errors: 0,
      error_details: [],
      flags: ["reused_after_tuning"],
      evidence_supplied: 18,
      cited_ids: 38,
      invalid_rows: 0,
      invalid_ids: 0,
      cross_family_ids: 0,
      cross_family_predictions: 0,
      routed_reviews: 12,
      duplicate_tasks: 0,
      latency_samples: 30,
      latency_measure: "upload_to_preview",
      latency_median_ms: { value: 0.879, reason: null },
      latency_max_ms: { value: 1.258, reason: null },
      prompt_tokens: { value: null, reason: "offline deterministic code; no model call" },
      completion_tokens: { value: null, reason: "offline deterministic code; no model call" },
      total_tokens: { value: null, reason: "offline deterministic code; no model call" },
      cost_usd: { value: null, reason: "offline deterministic code; no inference cost" },
    },
    {
      method: "keyword",
      split: "challenge",
      available: true,
      unavailable_reason: null,
      decisions: 18,
      correct: 5,
      tp: 1,
      fp: 3,
      fn: 3,
      precision: 0.25,
      recall: 0.25,
      errors: 0,
      error_details: [],
      flags: ["reused_after_tuning"],
      evidence_supplied: 4,
      cited_ids: 14,
      invalid_rows: 0,
      invalid_ids: 0,
      cross_family_ids: 0,
      cross_family_predictions: 0,
      routed_reviews: 12,
      duplicate_tasks: 0,
      latency_samples: 30,
      latency_measure: "keyword_search",
      latency_median_ms: { value: 0.025, reason: null },
      latency_max_ms: { value: 0.033, reason: null },
      prompt_tokens: { value: null, reason: "offline deterministic code; no model call" },
      completion_tokens: { value: null, reason: "offline deterministic code; no model call" },
      total_tokens: { value: null, reason: "offline deterministic code; no model call" },
      cost_usd: { value: null, reason: "offline deterministic code; no inference cost" },
    },
    {
      method: "model",
      split: "challenge",
      available: true,
      unavailable_reason: null,
      decisions: 18,
      correct: 9,
      tp: 0,
      fp: 1,
      fn: 4,
      precision: 0.0,
      recall: 0.0,
      errors: 1,
      error_details: ["K221: invalid_response: reply repeats a person"],
      flags: ["reused_after_tuning"],
      evidence_supplied: 17,
      cited_ids: 30,
      invalid_rows: 0,
      invalid_ids: 0,
      cross_family_ids: 0,
      cross_family_predictions: 0,
      routed_reviews: 12,
      duplicate_tasks: 0,
      latency_samples: 6,
      latency_measure: "model_call",
      latency_median_ms: { value: 4432.6, reason: null },
      latency_max_ms: { value: 5585.3, reason: null },
      prompt_tokens: { value: 3000, reason: null },
      completion_tokens: { value: 11712, reason: null },
      total_tokens: { value: 14712, reason: null },
      cost_usd: {
        value: null,
        reason: "price per token not configured; set both KINRECALL_FIREWORKS_INPUT_USD_PER_MTOK and KINRECALL_FIREWORKS_OUTPUT_USD_PER_MTOK",
      },
    },
  ],
  paired: [
    {
      left: "K219",
      right: "K359",
      family_id: "F49186",
      split: "challenge",
      cases: [
        {
          case_id: "K219",
          amendment_text: "We revise report D74929.",
          routes: [
            {
              person_id: "P125",
              gold: "review_discharge",
              predictions: {
                kinrecall: "review_discharge",
                keyword: "review_discharge",
                model: "missing_evidence",
              },
            },
          ],
        },
        {
          case_id: "K359",
          amendment_text: "Update to D74929.",
          routes: [
            {
              person_id: "P125",
              gold: "outside_trigger",
              predictions: {
                kinrecall: "outside_trigger",
                keyword: "review_discharge",
                model: "missing_evidence",
              },
            },
          ],
        },
      ],
    },
  ],
  failure_cases: [
    {
      case_id: "K219",
      split: "challenge",
      family_id: "F49186",
      index_person: "P100",
      relatives: ["P125"],
      amendment_text: "We revise report D74929. The classification of MYBPC3 MOCK-3109 has changed from likely pathogenic to uncertain significance.",
      documents: [
        {
          doc_id: "D74929",
          person_id: "P100",
          date: "2019-01-01",
          kind: "report",
          text: "Single familial finding MYBPC3 MOCK-3109 classified as likely pathogenic.",
        },
        {
          doc_id: "D90001",
          person_id: "P125",
          date: "2020-01-01",
          kind: "record",
          text: "MYBPC3 MOCK-3109 was not detected. Routine HCM screening ended on that basis.",
        },
      ],
    },
  ],
  operational: [
    {
      split: "challenge",
      qualifying_cases: 6,
      routed_reviews: 12,
      duplicate_tasks: 0,
      upload_to_preview_median_ms: { value: 0.879, reason: null },
      upload_to_preview_max_ms: { value: 1.258, reason: null },
      cross_family_ids: { kinrecall: 0, keyword: 0, model: 0 },
      cross_family_predictions: { kinrecall: 0, keyword: 0, model: 0 },
    },
  ],
  failures: [
    {
      split: "challenge",
      case_id: "K219",
      person_id: "P125",
      gold_route: "review_discharge",
      predictions: {
        kinrecall: "review_discharge",
        keyword: "review_discharge",
        model: "missing_evidence",
      },
      evidence: {
        kinrecall: ["D74929", "D90001"],
        keyword: ["D90001"],
        model: ["D74929"],
      },
      errors: {
        kinrecall: null,
        keyword: null,
        model: "invalid_response: reply repeats a person",
      },
    },
  ],
};

export function createFakeBackend(): FakeBackend {
  const state = {
    amendmentText: AS_ISSUED,
    reports: { R2: TEXTS.R2, R3: TEXTS.R3 } as Record<string, string>,
    tasks: [] as Task[],
    // The families the demo roster holds, plus any bundle a test uploads.
    families: ["F17", "F71"] as string[],
    bundles: {} as Record<string, Record<string, unknown>>,
  };
  const calls: { method: string; path: string; body: string | null }[] = [];
  const holds: {
    method: string;
    path: string;
    wait: Promise<void>;
    release: () => void;
  }[] = [];

  const hold = (method: string, path: string) => {
    let release = () => {};
    const wait = new Promise<void>((resolve) => {
      release = resolve;
    });
    const entry = {
      method: method.toUpperCase(),
      path,
      wait,
      release: () => release(),
    };
    holds.push(entry);
    return { release: entry.release };
  };

  const mayaRoute = () => {
    if (state.reports.R2 === DECLINED_R2) {
      return {
        route: "manual_review" as Route,
        reason:
          "the discharge states the amended finding was absent, but the stored " +
          "result says not_tested",
        citations: ["R1", "R2", "R3"],
      };
    }
    if (state.reports.R3 === ORTHOPEDIC_R3) {
      return {
        route: "missing_evidence" as Route,
        reason:
          "the discharge names no HCM plan, so a discharge from HCM surveillance is not documented",
        citations: ["R3", "A1"],
      };
    }
    if (state.reports.R3 === UNEXPLAINED_R3) {
      return {
        route: "missing_evidence" as Route,
        reason:
          "the HCM discharge states no reason tied to the amended finding, so the " +
          "reliance is not documented",
        citations: ["R3", "A1"],
      };
    }
    return ROUTED["F17-P2"];
  };

  const qualified = () => {
    const current = Object.entries(ROUTED).map(([personId, routed]) => {
      const effective = personId === "F17-P2" ? mayaRoute() : routed;
      return {
        person_id: personId,
        route: effective.route,
        reason: effective.reason,
        citations: effective.citations,
        task_id:
          state.tasks.find(
            (task) =>
              task.person_id === personId &&
              task.review_type === effective.route,
          )?.task_id ?? null,
        historical: false,
      };
    });
    const routedKeys = new Set(
      current.map((review) => `${review.person_id}:${review.route}`),
    );
    const historical = state.tasks
      .filter(
        (task) =>
          !routedKeys.has(`${task.person_id}:${task.review_type}`),
      )
      .map((task) => ({
        person_id: task.person_id,
        route: task.review_type,
        reason:
          "an assigned review for this relative stays open; the current input " +
          "no longer routes it this way",
        citations: task.source_refs,
        task_id: task.task_id,
        historical: true,
      }));
    return {
      gate: {
        amendment_id: "A1",
        status: "qualifies",
        reason: null,
        detail: null,
        amendment_finding: "V17",
        report_finding: "V17",
        amendment_previous_classification: "likely pathogenic",
        amendment_revised_classification: "variant of uncertain significance",
        report_classification: "likely pathogenic",
        amendment_laboratory: "LAB-HCM-01",
        report_laboratory: "LAB-HCM-01",
      },
      reviews: [...current, ...historical],
      issues: [],
    };
  };

  const mismatched = () => ({
    gate: {
      amendment_id: "A1",
      status: "outside_trigger",
      reason: "finding_mismatch",
      detail: "the amendment revises V18, the report states V17",
      amendment_finding: "V18",
      report_finding: "V17",
      amendment_previous_classification: "likely pathogenic",
      amendment_revised_classification: "variant of uncertain significance",
      report_classification: "likely pathogenic",
      amendment_laboratory: "LAB-HCM-01",
      report_laboratory: "LAB-HCM-01",
    },
    reviews: state.tasks.map((task) => ({
      person_id: task.person_id,
      route: task.review_type,
      reason:
        "an assigned review for this relative stays open; the current input no " +
        "longer routes it this way",
      citations: task.source_refs,
      task_id: task.task_id,
      historical: true,
    })),
    issues: [],
  });

  const unreadable = () => ({
    gate: {
      amendment_id: "A1",
      status: "outside_trigger",
      reason: "incomplete_extraction",
      detail: "the amendment could not be read as a typed event",
      amendment_finding: null,
      report_finding: null,
      amendment_previous_classification: null,
      amendment_revised_classification: null,
      report_classification: null,
      amendment_laboratory: "LAB-HCM-01",
      report_laboratory: null,
    },
    reviews: [],
    issues: [
      {
        code: "unsupported_fixture",
        record_id: "A1",
        field: null,
        detail: "no recorded draft for A1 with this content",
      },
    ],
  });

  const preview = () => {
    const body = {
      amendment_id: "A1",
      family_id: "F17",
      ...(state.amendmentText === AS_ISSUED
        ? qualified()
        : state.amendmentText === V18_AMENDMENT
          ? mismatched()
          : unreadable()),
    };
    return body;
  };

  const recordKey = (recordId: string): string => {
    if (recordId === "R2" && state.reports.R2 === DECLINED_R2) return "R2-declined";
    if (recordId === "R3" && state.reports.R3 === ORTHOPEDIC_R3) return "R3-orthopedics";
    if (recordId === "R3" && state.reports.R3 === UNEXPLAINED_R3) return "R3-unexplained";
    return recordId;
  };

  const evidence = (recordId: string) => {
    const record = RECORDS[recordKey(recordId)];
    const text =
      recordId === "A1"
        ? state.amendmentText
        : state.reports[recordId] ?? TEXTS[recordId];
    const quotes = record.quotes
      .map(([quote, claims]) => {
        const start = text.indexOf(quote);
        return start < 0
          ? null
          : {
              start,
              end: start + quote.length,
              quote,
              locator: "paragraph 1",
              claims,
            };
      })
      .filter((quote) => quote !== null);
    return {
      record_id: recordId,
      record_kind: recordId === "A1" ? "amendment" : "report",
      document_type: record.documentType,
      record_date: record.recordDate,
      person_id: record.personId,
      laboratory_id: "LAB-HCM-01",
      source_location: recordId === "A1" ? "seed/f17#A1" : `seed/f17#${recordId}`,
      text,
      quotes,
      issues: [],
    };
  };

  const json = (payload: unknown, status = 200) => ({
    ok: status < 400,
    status,
    json: async () => payload,
  });

  const fetchImpl = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const path = String(input);
    const method = (init?.method ?? "GET").toUpperCase();
    const body = typeof init?.body === "string" ? init.body : null;
    calls.push({ method, path, body });

    const heldIndex = holds.findIndex(
      (entry) => entry.method === method && entry.path === path,
    );
    if (heldIndex >= 0) {
      const [held] = holds.splice(heldIndex, 1);
      await held.wait;
    }

    if (path === "/api/eval/report") {
      return json(EVAL_REPORT);
    }
    if (path === "/api/health") {
      return json({
        status: "ok",
        service: "kinrecall-api",
        version: "0.1.0",
        database: "ok",
      });
    }
    if (path === "/api/families") {
      return json(state.families.map((family_id) => ({ family_id })));
    }
    const imported = /^\/api\/families\/([^/]+)\/import$/.exec(path);
    if (imported !== null && method === "POST") {
      // The upload the real server validates. The double accepts the bundle
      // as given, because a UI test renders what came back, never a route.
      const sent = JSON.parse(body ?? "{}") as Record<string, unknown>;
      if (sent.family_id !== imported[1]) {
        return json(
          { code: "invalid_bundle", detail: "the bundle names another family than the request" },
          400,
        );
      }
      if (!state.families.includes(imported[1])) state.families.push(imported[1]);
      state.bundles[imported[1]] = sent;
      return json(sent);
    }
    // A family a test uploaded serves its own roster, documents and
    // amendments from the stored bundle. No preview: routing stays on the
    // server, which the double does not imitate.
    const uploaded = state.bundles[String(path.split("/")[3])];
    if (uploaded !== undefined) {
      const family = String(uploaded.family_id);
      const people = (uploaded.people as Record<string, string>[]).map((person) => ({
        ...person,
        family_id: family,
      }));
      const documentRows = uploaded.documents as Record<string, string>[];
      const documents = documentRows.map((document) => ({
        ...document,
        family_id: family,
      }));
      const amendmentRows = uploaded.amendments as Record<string, string>[];
      const amendments: Record<string, string>[] = amendmentRows.map((amendment) => ({
        ...amendment,
        family_id: family,
      }));
      if (path === `/api/families/${family}/roster`) {
        return json({ family_id: family, people, links: uploaded.links ?? [] });
      }
      if (path === `/api/families/${family}/documents`) {
        return json(documents);
      }
      if (path === `/api/families/${family}/amendments`) {
        return json(amendments);
      }
      const uploadedAmendment = /^\/api\/families\/([^/]+)\/amendments\/([^/]+)$/.exec(
        path,
      );
      if (
        uploadedAmendment !== null &&
        uploadedAmendment[1] === family &&
        method === "GET"
      ) {
        const found = amendments.find(
          (entry) => entry.amendment_id === uploadedAmendment[2],
        );
        if (found !== undefined) {
          return json({ ...found, original_text: found.original_text ?? "" });
        }
      }
      if (path === `/api/families/${family}/reviews` && method === "GET") {
        return json([]);
      }
      const uploadedAmendmentVersions =
        /^\/api\/families\/([^/]+)\/amendments\/([^/]+)\/versions$/.exec(path);
      if (
        uploadedAmendmentVersions !== null &&
        uploadedAmendmentVersions[1] === family
      ) {
        return json([]);
      }
      if (path === `/api/families/${family}/previews` && method === "POST") {
        const sent = JSON.parse(body ?? "{}") as { amendment_id?: string };
        return json({
          amendment_id: sent.amendment_id ?? amendmentRows[0]?.amendment_id ?? "",
          family_id: family,
          gate: {
            amendment_id: sent.amendment_id ?? "",
            status: "outside_trigger",
            reason: "incomplete_extraction",
            detail: "the amendment could not be read as a typed event",
            amendment_finding: null,
            report_finding: null,
            amendment_previous_classification: null,
            amendment_revised_classification: null,
            report_classification: null,
            amendment_laboratory: null,
            report_laboratory: null,
          },
          reviews: [],
          issues: [],
        });
      }
      const uploadedRecord =
        /^\/api\/families\/([^/]+)\/records\/([^/]+)\/evidence$/.exec(path);
      if (uploadedRecord !== null && uploadedRecord[1] === family) {
        const document = documentRows.find(
          (entry) => entry.document_id === uploadedRecord[2],
        );
        if (document !== undefined) {
          return json({
            record_id: document.document_id,
            record_kind: "report",
            document_type: document.document_type,
            record_date: document.document_date,
            person_id: document.person_id,
            laboratory_id: document.laboratory_id ?? null,
            source_location: document.source_location,
            text: document.original_text,
            quotes: [],
            issues: [],
          });
        }
        const amendment = amendmentRows.find(
          (entry) => entry.amendment_id === uploadedRecord[2],
        );
        if (amendment !== undefined) {
          return json({
            record_id: amendment.amendment_id,
            record_kind: "amendment",
            document_type: "amendment",
            record_date: amendment.document_date,
            person_id: null,
            laboratory_id: amendment.laboratory_id ?? null,
            source_location: amendment.source_location,
            text: amendment.original_text,
            quotes: [],
            issues: [],
          });
        }
      }
      const uploadedVersions =
        /^\/api\/families\/([^/]+)\/documents\/([^/]+)\/versions$/.exec(path);
      if (uploadedVersions !== null && uploadedVersions[1] === family) {
        return json([]);
      }
    }
    if (path === "/api/families/F17/roster") {
      return json({ family_id: "F17", people: PEOPLE, links: LINKS });
    }
    if (path === "/api/families/F71/roster") {
      return json({
        family_id: "F71",
        people: [
          { person_id: "F71-P1", family_id: "F71", display_name: "Isolation relative" },
        ],
        links: [],
      });
    }
    if (path === "/api/families/F17/documents") {
      return json(DOCUMENTS);
    }
    if (path === "/api/families/F71/documents") {
      return json([]);
    }
    if (path === "/api/families/F17/amendments") {
      return json([
        {
          amendment_id: "A1",
          family_id: "F17",
          names_report_id: "R1",
          status: state.amendmentText === AS_ISSUED ? "staged" : "uploaded",
          document_date: "2026-12-14",
          source_location: "seed/f17#A1",
          laboratory_id: "LAB-HCM-01",
        },
      ]);
    }
    if (path === "/api/families/F71/amendments") {
      return json([]);
    }
    if (path === "/api/families/F17/amendments/A1") {
      return json({
        amendment_id: "A1",
        family_id: "F17",
        names_report_id: "R1",
        status: state.amendmentText === AS_ISSUED ? "staged" : "uploaded",
        document_date: "2026-12-14",
        source_location: "seed/f17#A1",
        laboratory_id: "LAB-HCM-01",
        original_text: state.amendmentText,
      });
    }
    if (path === "/api/families/F17/amendments/A1/versions") {
      return json([
        {
          version_id: "as-issued",
          label: "As issued · V17",
          detail: "The amendment the lab sent.",
          text: AS_ISSUED,
        },
        {
          version_id: "v18",
          label: "Same gene · V18",
          detail: "A different finding in the same gene.",
          text: V18_AMENDMENT,
        },
      ]);
    }
    if (path === "/api/families/F17/amendments/A1/text" && method === "PUT") {
      state.amendmentText = String(JSON.parse(body ?? "{}").text ?? "");
      return json({
        amendment_id: "A1",
        family_id: "F17",
        names_report_id: "R1",
        status: "uploaded",
        document_date: "2026-12-14",
        source_location: "seed/f17#A1",
        laboratory_id: "LAB-HCM-01",
        original_text: state.amendmentText,
      });
    }
    if (path === "/api/families/F17/previews" && method === "POST") {
      return json(preview());
    }
    if (path === "/api/families/F71/reviews" && method === "GET") {
      return json([]);
    }
    if (path === "/api/families/F17/reviews" && method === "GET") {
      return json(state.tasks);
    }
    if (path === "/api/families/F17/reviews" && method === "POST") {
      const sent = JSON.parse(body ?? "{}");
      const personId = String(sent.person_id);
      const routed = personId === "F17-P2" ? mayaRoute() : ROUTED[personId];
      const existing = state.tasks.find(
        (task) =>
          task.person_id === personId &&
          task.review_type === sent.review_type,
      );
      const citations =
        existing?.source_refs ??
        (routed?.route === sent.review_type ? routed.citations : []);
      const recordedAt = "2026-12-15T10:00:00+00:00";
      if (existing !== undefined) {
        existing.decision = sent.decision;
        existing.owner = sent.owner;
        existing.reviewer = sent.reviewer;
        existing.updated_at = recordedAt;
        existing.history.push({
          task_id: existing.task_id,
          action: "replaced",
          reviewer: sent.reviewer,
          owner: sent.owner,
          decision: sent.decision,
          source_refs: existing.source_refs,
          evidence: [],
          recorded_at: recordedAt,
          superseded_at: null,
        });
        return json(existing);
      }
      const task: Task = {
        task_id: `A1:${sent.person_id}:${sent.review_type}`,
        family_id: "F17",
        amendment_id: "A1",
        person_id: sent.person_id,
        review_type: sent.review_type,
        owner: sent.owner,
        reviewer: sent.reviewer,
        decision: sent.decision,
        source_refs: citations,
        evidence: citations.map((recordId) => ({
          reference: {
            document_id: recordId,
            quote: TEXTS[recordId] ?? "",
            locator: "document",
            span: null,
          },
          kind: recordId === "A1" ? "amendment" : "report",
          record_date: RECORDS[recordId].recordDate,
        })),
        created_at: recordedAt,
        updated_at: recordedAt,
        history: [
          {
            task_id: `A1:${sent.person_id}:${sent.review_type}`,
            action: "assigned",
            reviewer: sent.reviewer,
            owner: sent.owner,
            decision: sent.decision,
            source_refs: citations,
            evidence: [],
            recorded_at: recordedAt,
            superseded_at: null,
          },
        ],
      };
      state.tasks.push(task);
      return json(task);
    }
    const record = /^\/api\/families\/F17\/records\/([^/]+)\/evidence$/.exec(path);
    if (record !== null) {
      return json(evidence(record[1]));
    }
    const versions = /^\/api\/families\/F17\/documents\/([^/]+)\/versions$/.exec(path);
    if (versions !== null) {
      return json(RECORD_VERSIONS[versions[1]] ?? []);
    }
    const replacement = /^\/api\/families\/F17\/documents\/([^/]+)\/text$/.exec(path);
    if (replacement !== null && method === "PUT") {
      state.reports[replacement[1]] = String(JSON.parse(body ?? "{}").text ?? "");
      return json({ ...DOCUMENTS.find((doc) => doc.document_id === replacement[1]), original_text: state.reports[replacement[1]] });
    }
    return json({ code: "not_found", detail: `no fake route for ${method} ${path}` }, 404);
  }) as typeof fetch;

  return { fetch: fetchImpl, calls, state, hold };
}
