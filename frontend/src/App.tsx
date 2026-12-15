import { useEffect, useState } from "react";
import { fetchHealth, type HealthResponse } from "./api";

type AppState =
  | { kind: "loading" }
  | { kind: "health"; data: HealthResponse }
  | { kind: "unavailable" };

export default function App() {
  const [state, setState] = useState<AppState>({ kind: "loading" });

  useEffect(() => {
    let active = true;
    fetchHealth()
      .then((data) => {
        if (active) {
          setState({ kind: "health", data });
        }
      })
      .catch(() => {
        if (active) {
          setState({ kind: "unavailable" });
        }
      });
    return () => {
      active = false;
    };
  }, []);

  return (
    <main>
      <h1>KinRecall</h1>
      {state.kind === "loading" && <p>Checking API health</p>}
      {state.kind === "unavailable" && (
        <p data-testid="api-unavailable">
          The KinRecall API is unavailable. Start the backend and reload.
        </p>
      )}
      {state.kind === "health" && (
        <dl>
          <dt>Service</dt>
          <dd>{state.data.service}</dd>
          <dt>Version</dt>
          <dd>{state.data.version}</dd>
          <dt>Status</dt>
          <dd data-testid="health-status">{state.data.status}</dd>
          <dt>Database</dt>
          <dd data-testid="health-database">{state.data.database}</dd>
        </dl>
      )}
    </main>
  );
}
