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
  fetchFamilies,
  fetchPreview,
  fetchRecordVersions,
  fetchReviews,
  fetchRoster,
  fetchVersions,
  replaceAmendmentText,
  replaceRecordText,
  type AssignmentBody,
  type RecordEvidence,
  type RecordVersion,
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
  //: Bumped after every write, so a reader of a written record re-reads it.
  const [revision, setRevision] = useState(0);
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
        setRevision((count) => count + 1);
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

  const replaceRecord = useCallback(
    (recordId: string, text: string) =>
      run(() => replaceRecordText(familyId, recordId, text)),
    [familyId, run],
  );

  return {
    state,
    error,
    busy,
    revision,
    reload,
    replaceText,
    replaceRecord,
    assign,
    dismissError: () => setError(null),
  };
}

/** Every family ID the roster holds, refreshed after an upload. */
export function useFamilies() {
  const [families, setFamilies] = useState<string[] | null>(null);

  const refresh = useCallback(async () => {
    try {
      const listed = await fetchFamilies();
      setFamilies(listed.map((family) => family.familyId));
    } catch {
      // The health badge in the header already reports an unreachable API,
      // so the family switch keeps whatever it last showed.
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  return { families, refresh };
}

/** One record's evidence, and the wordings the demo can replace it with. */
export function useRecord(
  familyId: string,
  recordId: string | null,
  revision: number,
) {
  const [state, setState] = useState<EvidenceState>({ kind: "idle" });
  const [versions, setVersions] = useState<RecordVersion[]>([]);
  const generation = useRef(0);

  useEffect(() => {
    if (recordId === null) {
      setState({ kind: "idle" });
      setVersions([]);
      return;
    }
    const current = ++generation.current;
    setState({ kind: "loading" });
    Promise.all([
      fetchEvidence(familyId, recordId),
      fetchRecordVersions(familyId, recordId),
    ])
      .then(([evidence, recordVersions]) => {
        if (current !== generation.current) return;
        setState({ kind: "ready", evidence });
        setVersions(recordVersions);
      })
      .catch((failure: unknown) => {
        if (current !== generation.current) return;
        setState({ kind: "failed", message: messageOf(failure) });
        setVersions([]);
      });
  }, [familyId, recordId, revision]);

  return { state, versions };
}
