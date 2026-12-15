import { useEffect, useState } from "react";

import { fetchHealth, type Person, type PersonReview } from "./api";
import { AmendmentPane } from "./components/AmendmentPane";
import { ChangeBand } from "./components/ChangeBand";
import { EvaluationView } from "./components/EvaluationView";
import { EvidencePane } from "./components/EvidencePane";
import { FamilyTree } from "./components/FamilyTree";
import { ReviewHistory } from "./components/ReviewHistory";
import { Timeline } from "./components/Timeline";
import { Worklist } from "./components/Worklist";
import { useRecord, useWorkbench } from "./useWorkbench";
import {
  defaultPersonId,
  documentById,
  personById,
  reviewByPerson,
  sourcePersonId,
  taskByPerson,
  timelineFor,
  treeLayout,
  type Selection,
  type Workbench,
} from "./workbench";

const FAMILIES = [
  { id: "F17", label: "F17 · case family" },
  { id: "F71", label: "F71 · isolation" },
] as const;

type HealthState =
  | { kind: "checking" }
  | { kind: "answered"; status: string; database: string }
  | { kind: "unavailable" };

export default function App() {
  const [view, setView] = useState<"workbench" | "evaluation">("workbench");
  const [familyId, setFamilyId] = useState<string>(FAMILIES[0].id);
  const [health, setHealth] = useState<HealthState>({ kind: "checking" });
  const [selection, setSelection] = useState<Selection>({
    personId: null,
    recordId: null,
  });
  const workbench = useWorkbench(familyId);
  const record = useRecord(familyId, selection.recordId, workbench.revision);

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

  const ready = workbench.state.kind === "ready" ? workbench.state.workbench : null;

  useEffect(() => {
    setSelection({ personId: null, recordId: null });
  }, [familyId]);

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
      const review = reviewByPerson(ready.preview).get(personId ?? "");
      return { personId, recordId: review?.citations[0] ?? null };
    });
  }, [ready]);

  const selectPerson = (person: Person) => {
    if (ready === null) return;
    const review = reviewByPerson(ready.preview).get(person.personId);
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
            {FAMILIES.map((family) => (
              <button
                key={family.id}
                type="button"
                className="family-button"
                aria-pressed={familyId === family.id}
                onClick={() => setFamilyId(family.id)}
              >
                {family.label}
              </button>
            ))}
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

      <p className="notice" role="note">
        <strong>Synthetic demo data.</strong> No real patient records and no
        patient contact. The app stops at a review assignment, and a clinician
        reviews every match.
      </p>

      {health.kind === "unavailable" && (
        <p className="banner banner--error" data-testid="api-unavailable">
          The KinRecall API is unavailable. Start the backend and reload.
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

      {view === "workbench" && workbench.state.kind === "loading" && (
        <p className="banner" data-testid="loading">
          Loading the {familyId} roster
        </p>
      )}

      {view === "workbench" && workbench.state.kind === "unavailable" && (
        <p className="banner banner--error" data-testid="workbench-unavailable">
          {workbench.state.message}
        </p>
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
  onReplaceRecord,
  onAssign,
}: WorkbenchProps) {
  const people = personById(workbench.roster);
  const documents = documentById(workbench.documents);
  const routes = reviewByPerson(workbench.preview);
  const tasks = taskByPerson(workbench.tasks);
  const source = sourcePersonId(workbench.documents, workbench.amendment);
  const layout = treeLayout(workbench.roster, routes, source);
  const selectedPerson =
    selection.personId === null ? null : people.get(selection.personId) ?? null;
  const selectedReview: PersonReview | undefined =
    selection.personId === null ? undefined : routes.get(selection.personId);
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
          versions={workbench.versions}
          issues={workbench.preview?.issues ?? []}
          busy={busy}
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
