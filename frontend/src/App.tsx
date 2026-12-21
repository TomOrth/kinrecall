import { useEffect, useMemo, useRef, useState } from "react";

import {
  fetchHealth,
  uploadFamilyBundle,
  type Person,
  type PersonReview,
} from "./api";
import { AmendmentPane } from "./components/AmendmentPane";
import { ChangeBand } from "./components/ChangeBand";
import { EvaluationView } from "./components/EvaluationView";
import { EvidencePane } from "./components/EvidencePane";
import { FamilyTree } from "./components/FamilyTree";
import { ReviewHistory } from "./components/ReviewHistory";
import { Timeline } from "./components/Timeline";
import { Worklist } from "./components/Worklist";
import { useRecord, useFamilies, useWorkbench, messageOf } from "./useWorkbench";
import {
  defaultPersonId,
  documentById,
  personById,
  reviewByPerson,
  reviewForPerson,
  sourcePersonId,
  taskByKey,
  timelineFor,
  treeLayout,
  type Selection,
  type Workbench,
} from "./workbench";

const FAMILY_LABELS: Record<string, string> = {
  F17: "F17 · case family",
  F71: "F71 · isolation",
};

const familyLabel = (familyId: string) => FAMILY_LABELS[familyId] ?? familyId;

type HealthState =
  | { kind: "checking" }
  | { kind: "answered"; status: string; database: string }
  | { kind: "unavailable" };

export default function App() {
  const [view, setView] = useState<"workbench" | "evaluation">("workbench");
  const { state: familiesState, refresh: refreshFamilies } = useFamilies();
  const [familyId, setFamilyId] = useState<string>("F17");
  const [amendmentId, setAmendmentId] = useState<string | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const fileInput = useRef<HTMLInputElement | null>(null);
  const [health, setHealth] = useState<HealthState>({ kind: "checking" });
  const [selection, setSelection] = useState<Selection>({
    personId: null,
    recordId: null,
  });
  const families = familiesState.kind === "ready" ? familiesState.families : null;
  const selectedFamilyId =
    families === null
      ? null
      : families.includes(familyId)
        ? familyId
        : families[0] ?? null;
  const workbench = useWorkbench(selectedFamilyId, amendmentId);
  const record = useRecord(familyId, selection.recordId, workbench.revision);
  const activeFamily = useRef(familyId);
  activeFamily.current = familyId;

  useEffect(() => {
    let active = true;
    fetchHealth()
      .then((response) => {
        if (active) {
          setHealth({
            kind: "answered",
            status: response.status,
            database: response.database,
          });
        }
      })
      .catch(() => {
        if (active) setHealth({ kind: "unavailable" });
      });
    return () => {
      active = false;
    };
  }, []);

  const ready =
    workbench.state.kind === "ready" &&
    workbench.state.workbench.familyId === selectedFamilyId
      ? workbench.state.workbench
      : null;
  const unavailableMessage =
    familiesState.kind === "failed"
      ? familiesState.message
      : workbench.state.kind === "unavailable"
        ? workbench.state.message
        : null;

  useEffect(() => {
    setAmendmentId(null);
    setSelection({ personId: null, recordId: null });
  }, [familyId]);

  // A family the roster no longer holds, such as after a fresh database,
  // falls back to the first one it does.
  useEffect(() => {
    if (families === null || families.length === 0) return;
    if (!families.includes(familyId)) setFamilyId(families[0]);
  }, [families, familyId]);

  const loadFamilyFile = async (file: File) => {
    const startedFamily = activeFamily.current;
    setUploading(true);
    setUploadError(null);
    try {
      const uploaded = await uploadFamilyBundle(await file.text());
      await refreshFamilies();
      if (activeFamily.current !== startedFamily) {
        // The counselor moved to another family while the upload was in
        // flight. Keep their selection; the refreshed roster still lists the
        // imported family.
        return;
      }
      if (uploaded === activeFamily.current) {
        // The ID is unchanged, so the family effect will not run. Reload the
        // workbench and re-read any selected evidence explicitly.
        await workbench.refresh();
      } else {
        setFamilyId(uploaded);
      }
    } catch (failure) {
      setUploadError(messageOf(failure));
    } finally {
      setUploading(false);
    }
  };

  useEffect(() => {
    if (ready === null) return;
    const source = sourcePersonId(ready.documents, ready.amendment);
    setSelection((current) => {
      if (
        current.personId !== null &&
        ready.roster.people.some((person) => person.personId === current.personId)
      ) {
        return current;
      }
      const personId = defaultPersonId(ready, source);
      const review = reviewForPerson(ready.preview, personId);
      return { personId, recordId: review?.citations[0] ?? null };
    });
  }, [ready]);

  const selectPerson = (person: Person) => {
    if (ready === null) return;
    const review = reviewForPerson(ready.preview, person.personId);
    const own = ready.documents.find(
      (document) => document.personId === person.personId,
    );
    setSelection({
      personId: person.personId,
      recordId: review?.citations[0] ?? own?.documentId ?? null,
    });
  };

  const openRecord = (recordId: string) => {
    setSelection((current) => ({ ...current, recordId }));
  };

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <h1>KinRecall</h1>
          <p>Amendment worklist for an HCM clinic</p>
        </div>
        <nav className="view-switch" aria-label="View">
          <button
            type="button"
            className="family-button"
            aria-pressed={view === "workbench"}
            onClick={() => setView("workbench")}
          >
            Workbench
          </button>
          <button
            type="button"
            className="family-button"
            aria-pressed={view === "evaluation"}
            onClick={() => setView("evaluation")}
          >
            Evaluation
          </button>
        </nav>
        {view === "workbench" && (
          <nav className="families" aria-label="Family">
            {(families ?? []).map((family) => (
              <button
                key={family}
                type="button"
                className="family-button"
                aria-pressed={selectedFamilyId === family}
                onClick={() => setFamilyId(family)}
              >
                {familyLabel(family)}
              </button>
            ))}
            {!(familiesState.kind === "ready" && familiesState.families.length === 0) && (
              <button
                type="button"
                className="family-button"
                disabled={uploading}
                onClick={() => fileInput.current?.click()}
              >
                {uploading ? "Uploading…" : "Load family data"}
              </button>
            )}
            <input
              ref={fileInput}
              type="file"
              accept="application/json,.json"
              hidden
              data-testid="family-file"
              onChange={(event) => {
                const file = event.target.files?.[0];
                event.target.value = "";
                if (file !== undefined) void loadFamilyFile(file);
              }}
            />
          </nav>
        )}
        <div className="health" aria-live="polite">
          <span className="section-label">API</span>
          <span data-testid="health-status">
            {health.kind === "answered"
              ? health.status
              : health.kind === "checking"
                ? "checking"
                : "unavailable"}
          </span>
          <span className="section-label">database</span>
          <span data-testid="health-database">
            {health.kind === "answered" ? health.database : "—"}
          </span>
        </div>
      </header>

      {health.kind === "unavailable" && (
        <p className="banner banner--error" data-testid="api-unavailable">
          The KinRecall API is unavailable. Start the backend and reload.
        </p>
      )}

      {uploadError !== null && (
        <p className="banner banner--error" data-testid="upload-error">
          {uploadError}
          <button
            type="button"
            className="link"
            onClick={() => setUploadError(null)}
          >
            Dismiss
          </button>
        </p>
      )}

      {view === "evaluation" && <EvaluationView />}

      {view === "workbench" && workbench.error !== null && (
        <p className="banner banner--error" data-testid="action-error">
          {workbench.error}
          <button type="button" className="link" onClick={workbench.dismissError}>
            Dismiss
          </button>
        </p>
      )}

      {view === "workbench" && unavailableMessage !== null && (
        <p className="banner banner--error" data-testid="workbench-unavailable">
          {unavailableMessage}
        </p>
      )}

      {view === "workbench" &&
        (familiesState.kind === "loading" ||
          workbench.state.kind === "loading" ||
          (workbench.state.kind === "ready" && ready === null)) && (
        <p className="banner" data-testid="loading">
          {familiesState.kind === "loading"
            ? "Loading the family roster"
            : `Loading the ${selectedFamilyId ?? familyId} roster`}
        </p>
      )}

      {view === "workbench" &&
        familiesState.kind === "ready" &&
        familiesState.families.length === 0 && (
          <section
            className="empty-state"
            data-testid="no-families"
            aria-labelledby="no-families-heading"
          >
            <div className="empty-state__card">
              <h2 id="no-families-heading">No family data loaded</h2>
              <p>
                Load a family bundle to open its roster, records and amendments.
                Nothing is read until one is loaded.
              </p>
              <div className="empty-state__actions">
                <button
                  type="button"
                  className="button"
                  disabled={uploading}
                  onClick={() => fileInput.current?.click()}
                >
                  {uploading ? "Uploading…" : "Load family data"}
                </button>
              </div>
            </div>
          </section>
        )}

      {view === "workbench" && ready !== null && (
        <Workbench
          workbench={ready}
          selection={selection}
          record={record}
          busy={workbench.busy}
          onSelectPerson={selectPerson}
          onOpenRecord={openRecord}
          onReload={workbench.reload}
          onReplaceText={(text) => {
            if (ready.amendment !== null) {
              void workbench.replaceText(ready.amendment.amendmentId, text);
            }
          }}
          onSelectAmendment={(id) => setAmendmentId(id)}
          onReplaceRecord={(recordId, text) => {
            void workbench.replaceRecord(recordId, text);
          }}
          onAssign={(body) => {
            void workbench.assign(body);
          }}
        />
      )}
    </div>
  );
}

type WorkbenchProps = {
  workbench: Workbench;
  selection: Selection;
  record: ReturnType<typeof useRecord>;
  busy: boolean;
  onSelectPerson: (person: Person) => void;
  onOpenRecord: (recordId: string) => void;
  onReload: () => Promise<void>;
  onReplaceText: (text: string) => void;
  onSelectAmendment: (amendmentId: string) => void;
  onReplaceRecord: (recordId: string, text: string) => void;
  onAssign: Parameters<typeof Worklist>[0]["onAssign"];
};

function Workbench({
  workbench,
  selection,
  record,
  busy,
  onSelectPerson,
  onOpenRecord,
  onReload,
  onReplaceText,
  onSelectAmendment,
  onReplaceRecord,
  onAssign,
}: WorkbenchProps) {
  // The workbench object is replaced wholesale on every reload, so one
  // dependency keeps the joins and the recursive layout from being recomputed
  // on every selection, busy, or revision re-render.
  const people = useMemo(() => personById(workbench.roster), [workbench]);
  const documents = useMemo(() => documentById(workbench.documents), [workbench]);
  const routes = useMemo(() => reviewByPerson(workbench.preview), [workbench]);
  const tasks = useMemo(() => taskByKey(workbench.tasks), [workbench]);
  const source = useMemo(
    () => sourcePersonId(workbench.documents, workbench.amendment),
    [workbench],
  );
  const layout = useMemo(
    () => treeLayout(workbench.roster, routes, source),
    [workbench, routes, source],
  );
  const selectedPerson =
    selection.personId === null ? null : people.get(selection.personId) ?? null;
  const selectedReview: PersonReview | undefined = reviewForPerson(
    workbench.preview,
    selection.personId,
  );
  const entries = timelineFor(
    workbench.documents,
    selection.personId,
    workbench.amendment,
    selectedReview,
  );
  const sourceDocument =
    workbench.amendment?.namesReportId === null ||
    workbench.amendment === null
      ? null
      : documents.get(workbench.amendment.namesReportId) ?? null;

  return (
    <>
      <ChangeBand
        gate={workbench.preview?.gate ?? null}
        amendment={workbench.amendment}
        sourceDocument={sourceDocument}
        onOpenRecord={onOpenRecord}
      />
      <main className="workbench">
      <div className="column column--amendment">
        <AmendmentPane
          amendment={workbench.amendment}
          amendments={workbench.amendments}
          versions={workbench.versions}
          issues={workbench.preview?.issues ?? []}
          unread={workbench.preview?.gate?.reason === "incomplete_extraction"}
          busy={busy}
          onSelectAmendment={onSelectAmendment}
          onReplaceText={onReplaceText}
        />
      </div>

      <div className="column column--family">
        <section className="pane" aria-labelledby="family-heading">
          <header className="pane__header">
            <h2 id="family-heading">
              Family
              <span className="pane__subject">{workbench.roster.familyId}</span>
            </h2>
            <span className="chip chip--quiet" data-testid="people-count">
              {workbench.roster.people.length}{" "}
              {workbench.roster.people.length === 1 ? "person" : "people"}
            </span>
          </header>
          <FamilyTree
            layout={layout}
            selectedPersonId={selection.personId}
            onSelect={onSelectPerson}
          />
          {source !== null && workbench.amendment?.namesReportId && (
            <p className="tree-caption">
              {people.get(source)?.displayName ?? source} holds{" "}
              <span className="mono">{workbench.amendment.namesReportId}</span>,
              the report <span className="mono">{workbench.amendment.amendmentId}</span>{" "}
              revises. The source case is never on the worklist.
            </p>
          )}
        </section>

        <Worklist
          preview={workbench.preview}
          people={people}
          tasks={tasks}
          amendmentId={workbench.amendment?.amendmentId ?? null}
          busy={busy}
          selectedPersonId={selection.personId}
          onSelectPerson={(personId) => {
            const person = people.get(personId);
            if (person !== undefined) onSelectPerson(person);
          }}
          onOpenRecord={onOpenRecord}
          onAssign={onAssign}
        />

        <ReviewHistory
          tasks={workbench.tasks}
          people={people}
          busy={busy}
          onReload={() => {
            void onReload();
          }}
        />
      </div>

      <div className="column column--evidence">
        <Timeline
          person={selectedPerson}
          people={people}
          entries={entries}
          selectedRecordId={selection.recordId}
          onOpenRecord={onOpenRecord}
        />
        <EvidencePane
          recordId={selection.recordId}
          state={record.state}
          versions={record.versions}
          people={people}
          busy={busy}
          onReplaceRecord={onReplaceRecord}
        />
      </div>
      </main>
    </>
  );
}
