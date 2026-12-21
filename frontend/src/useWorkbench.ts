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
  | { kind: "no-family" }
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

async function readWorkbench(
  familyId: string,
  amendmentId: string | null,
): Promise<Workbench> {
  const [roster, documents, amendments] = await Promise.all([
    fetchRoster(familyId),
    fetchDocuments(familyId),
    fetchAmendments(familyId),
  ]);
  const listed =
    amendments.find((entry) => entry.amendmentId === amendmentId) ??
    amendments[0] ??
    null;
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
  return {
    familyId,
    roster,
    documents,
    amendments,
    amendment,
    versions,
    preview,
    tasks,
  };
}

export function useWorkbench(
  familyId: string | null,
  amendmentId: string | null = null,
) {
  const [state, setState] = useState<WorkbenchState>(
    familyId === null ? { kind: "no-family" } : { kind: "loading" },
  );
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  //: Bumped after every write, so a reader of a written record re-reads it.
  const [revision, setRevision] = useState(0);
  const generation = useRef(0);
  //: The family currently on screen. A callback captured for an earlier
  //: family checks this before applying anything, so a late write or read
  //: can never put another family's records under the selected family.
  const activeFamily = useRef(familyId);
  activeFamily.current = familyId;
  //: Invalidates writes and refreshes still in flight when the family changes.
  const operations = useRef(0);

  const reload = useCallback(async () => {
    if (familyId === null) {
      setState({ kind: "no-family" });
      return;
    }
    const requestedFamily = familyId;
    const current = ++generation.current;
    try {
      const workbench = await readWorkbench(requestedFamily, amendmentId);
      if (
        current === generation.current &&
        activeFamily.current === requestedFamily &&
        workbench.familyId === requestedFamily
      ) {
        setState({ kind: "ready", workbench });
      }
    } catch (failure) {
      if (
        current === generation.current &&
        activeFamily.current === requestedFamily
      ) {
        setState({ kind: "unavailable", message: messageOf(failure) });
      }
    }
  }, [familyId, amendmentId]);

  useEffect(() => {
    operations.current += 1;
    setError(null);
    setBusy(false);
    if (familyId === null) {
      setState({ kind: "no-family" });
      return;
    }
    setState({ kind: "loading" });
    void reload();
  }, [familyId, reload]);

  const refresh = useCallback(async () => {
    if (familyId === null) return;
    const requestedFamily = familyId;
    await reload();
    if (activeFamily.current !== requestedFamily) return;
    // Bump the revision even when the family ID did not change, so a record
    // pane re-reads its evidence after a reimport.
    setRevision((count) => count + 1);
  }, [familyId, reload]);

  const run = useCallback(
    async (action: () => Promise<unknown>) => {
      if (familyId === null) return;
      const requestedFamily = familyId;
      const token = operations.current;
      setBusy(true);
      setError(null);
      try {
        await action();
        if (activeFamily.current !== requestedFamily) return;
        // A write can finish after the counselor switched away and back. The
        // family is active again, so reload it to show what the write stored.
        await reload();
        if (activeFamily.current !== requestedFamily) return;
        setRevision((count) => count + 1);
      } catch (failure) {
        if (activeFamily.current === requestedFamily) {
          setError(messageOf(failure));
        }
      } finally {
        if (
          token === operations.current &&
          activeFamily.current === requestedFamily
        ) {
          setBusy(false);
        }
      }
    },
    [familyId, reload],
  );

  const replaceText = useCallback(
    (amendmentId: string, text: string) => {
      if (familyId === null) return;
      return run(() => replaceAmendmentText(familyId, amendmentId, text));
    },
    [familyId, run],
  );

  const assign = useCallback(
    (body: AssignmentBody) => {
      if (familyId === null) return;
      return run(() => assignReview(familyId, body));
    },
    [familyId, run],
  );

  const replaceRecord = useCallback(
    (recordId: string, text: string) => {
      if (familyId === null) return;
      return run(() => replaceRecordText(familyId, recordId, text));
    },
    [familyId, run],
  );

  return {
    state,
    error,
    busy,
    revision,
    reload,
    refresh,
    replaceText,
    replaceRecord,
    assign,
    dismissError: () => setError(null),
  };
}

export type FamiliesState =
  | { kind: "loading" }
  | { kind: "failed"; message: string }
  | { kind: "ready"; families: string[] };

/** Every family ID the roster holds, refreshed after an upload. */
export function useFamilies() {
  const [state, setState] = useState<FamiliesState>({ kind: "loading" });

  const refresh = useCallback(async () => {
    try {
      const listed = await fetchFamilies();
      setState({
        kind: "ready",
        families: listed.map((family) => family.familyId),
      });
    } catch (failure) {
      // Keep the family switch on the last list it showed; a first load that
      // fails reports the reason so the page can say the API is unreachable.
      setState((current) =>
        current.kind === "ready"
          ? current
          : { kind: "failed", message: messageOf(failure) },
      );
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  return { state, refresh };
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
  const activeFamily = useRef(familyId);
  activeFamily.current = familyId;

  useEffect(() => {
    const current = ++generation.current;
    if (recordId === null) {
      setState({ kind: "idle" });
      setVersions([]);
      return;
    }
    const requestedFamily = familyId;
    setState({ kind: "loading" });
    Promise.all([
      fetchEvidence(requestedFamily, recordId),
      fetchRecordVersions(requestedFamily, recordId),
    ])
      .then(([evidence, recordVersions]) => {
        if (
          current !== generation.current ||
          activeFamily.current !== requestedFamily
        ) {
          return;
        }
        setState({ kind: "ready", evidence });
        setVersions(recordVersions);
      })
      .catch((failure: unknown) => {
        if (
          current !== generation.current ||
          activeFamily.current !== requestedFamily
        ) {
          return;
        }
        setState({ kind: "failed", message: messageOf(failure) });
        setVersions([]);
      });
  }, [familyId, recordId, revision]);

  return { state, versions };
}
