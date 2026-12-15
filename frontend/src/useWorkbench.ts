/**
 * Server state for the workbench, one family at a time.
 *
 * Every decision the app shows comes from the API, so this hook's only jobs
 * are to load one family, to re-read it after a write, and to keep a stale
 * load from overwriting a newer one. A load that fails leaves the previous
 * answer on screen and reports why in the banner instead of blanking a pane.
 */

import { useCallback, useEffect, useRef, useState } from "react";

import {
  ApiError,
  assignReview,
  fetchAmendment,
  fetchAmendments,
  fetchDocuments,
  fetchEvidence,
  fetchPreview,
  fetchReviews,
  fetchRoster,
  fetchVersions,
  replaceAmendmentText,
  type AssignmentBody,
  type RecordEvidence,
} from "./api";
import type { Workbench } from "./workbench";

export type WorkbenchState =
  | { kind: "loading" }
  | { kind: "unavailable"; message: string }
  | { kind: "ready"; workbench: Workbench };

export type EvidenceState =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "ready"; evidence: RecordEvidence }
  | { kind: "failed"; message: string };

export function messageOf(failure: unknown): string {
  if (failure instanceof ApiError) return failure.message;
  if (failure instanceof Error && failure.message) return failure.message;
  return "the KinRecall API is unavailable";
}

async function readWorkbench(familyId: string): Promise<Workbench> {
  const [roster, documents, amendments] = await Promise.all([
    fetchRoster(familyId),
    fetchDocuments(familyId),
    fetchAmendments(familyId),
  ]);
  const listed = amendments[0] ?? null;
  const amendment =
    listed === null ? null : await fetchAmendment(familyId, listed.amendmentId);
  const [versions, preview, tasks] = await Promise.all([
    amendment === null
      ? Promise.resolve([])
      : fetchVersions(familyId, amendment.amendmentId),
    amendment === null
      ? Promise.resolve(null)
      : fetchPreview(familyId, amendment.amendmentId),
    fetchReviews(familyId),
  ]);
  return { familyId, roster, documents, amendment, versions, preview, tasks };
}

export function useWorkbench(familyId: string) {
  const [state, setState] = useState<WorkbenchState>({ kind: "loading" });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const generation = useRef(0);

  const reload = useCallback(async () => {
    const current = ++generation.current;
    try {
      const workbench = await readWorkbench(familyId);
      if (current === generation.current) setState({ kind: "ready", workbench });
    } catch (failure) {
      if (current === generation.current) {
        setState({ kind: "unavailable", message: messageOf(failure) });
      }
    }
  }, [familyId]);

  useEffect(() => {
    setState({ kind: "loading" });
    setError(null);
    void reload();
  }, [reload]);

  const run = useCallback(
    async (action: () => Promise<unknown>) => {
      setBusy(true);
      setError(null);
      try {
        await action();
        await reload();
      } catch (failure) {
        setError(messageOf(failure));
      } finally {
        setBusy(false);
      }
    },
    [reload],
  );

  const replaceText = useCallback(
    (amendmentId: string, text: string) =>
      run(() => replaceAmendmentText(familyId, amendmentId, text)),
    [familyId, run],
  );

  const assign = useCallback(
    (body: AssignmentBody) => run(() => assignReview(familyId, body)),
    [familyId, run],
  );

  return {
    state,
    error,
    busy,
    reload,
    replaceText,
    assign,
    dismissError: () => setError(null),
  };
}

export function useEvidence(familyId: string, recordId: string | null) {
  const [state, setState] = useState<EvidenceState>({ kind: "idle" });
  const generation = useRef(0);

  useEffect(() => {
    if (recordId === null) {
      setState({ kind: "idle" });
      return;
    }
    const current = ++generation.current;
    setState({ kind: "loading" });
    fetchEvidence(familyId, recordId)
      .then((evidence) => {
        if (current === generation.current) setState({ kind: "ready", evidence });
      })
      .catch((failure: unknown) => {
        if (current === generation.current) {
          setState({ kind: "failed", message: messageOf(failure) });
        }
      });
  }, [familyId, recordId]);

  return state;
}
