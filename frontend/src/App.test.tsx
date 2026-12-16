import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

import App from "./App";
import { createFakeBackend, type FakeBackend } from "./test/fakeBackend";

let backend: FakeBackend;

beforeEach(() => {
  backend = createFakeBackend();
  vi.stubGlobal("fetch", backend.fetch);
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

async function openWorkbench() {
  render(<App />);
  await screen.findByTestId("review-F17-P2-review_discharge");
}

/** A file whose text the app can read. jsdom's File does not implement
 * `Blob.text()`, and every real browser does. */
function uploadFile(content: string, name: string): File {
  const file = new File([content], name, { type: "application/json" });
  Object.defineProperty(file, "text", { value: async () => content });
  return file;
}

describe("KinRecall workbench", () => {
  it("leads with the synthetic-data notice and marks the parent as the source", async () => {
    await openWorkbench();

    expect(screen.getByText("Synthetic demo data.")).toBeTruthy();
    const tree = screen.getByTestId("family-tree");
    expect(within(tree).getByRole("button", { name: "Parent, Source case" })).toBeTruthy();
    expect(within(tree).getByRole("button", { name: "Maya, Review discharge" })).toBeTruthy();
    expect(screen.getByText(/holds/).textContent).toContain("R1");
  });

  it("shows Maya's discharge review with all four source references", async () => {
    await openWorkbench();

    const maya = screen.getByTestId("review-F17-P2-review_discharge");
    expect(within(maya).getByTestId("route-label").textContent).toBe(
      "Review prior discharge",
    );
    expect(within(maya).getByTestId("review-reason").textContent).toContain(
      "discharge from HCM surveillance that rested on it",
    );
    for (const citation of ["R1", "R2", "R3", "A1"]) {
      expect(within(maya).getByRole("button", { name: citation })).toBeTruthy();
    }
  });

  it("distinguishes Eli's resumed care from Jo's missing evidence", async () => {
    await openWorkbench();

    const eli = screen.getByTestId("review-F17-P3-reconcile_active");
    expect(within(eli).getByTestId("route-label").textContent).toBe(
      "Reconcile existing care",
    );
    expect(within(eli).getByTestId("review-reason").textContent).toContain(
      "care already resumed",
    );

    const jo = screen.getByTestId("review-F17-P4-missing_evidence");
    expect(within(jo).getByTestId("route-label").textContent).toBe(
      "Request evidence",
    );
    expect(within(jo).getByTestId("review-reason").textContent).toContain(
      "asks for the original report",
    );
  });

  it("shows the old and new wording next to each other", async () => {
    await openWorkbench();

    const wording = screen.getByTestId("change-terms");
    expect(wording.textContent).toContain("likely pathogenic");
    expect(wording.textContent).toContain("variant of uncertain significance");
    expect(wording.textContent).toContain("R1");
    expect(wording.textContent).toContain("A1");
  });

  it("opens a citation and highlights the stored paragraph", async () => {
    await openWorkbench();

    const maya = screen.getByTestId("review-F17-P2-review_discharge");
    fireEvent.click(within(maya).getByRole("button", { name: "R3" }));

    await waitFor(() => {
      expect(screen.getByTestId("document-text").textContent).toContain(
        "we have discharged her from routine HCM surveillance",
      );
    });
    const quotes = screen.getAllByTestId("quote");
    expect(quotes.length).toBeGreaterThan(0);
    expect(quotes[0].textContent).toContain("discharged her from routine HCM");
  });

  it("removes the match when the amendment names another variant", async () => {
    await openWorkbench();

    fireEvent.click(screen.getByRole("button", { name: "Same gene · V18" }));

    await waitFor(() => {
      expect(screen.getByTestId("gate-reason").textContent).toBe(
        "Different finding",
      );
    });
    expect(screen.getByTestId("no-match")).toBeTruthy();
    expect(screen.getByTestId("worklist-count").textContent).toBe("0 relatives");
    expect(screen.getByTestId("gate-verdict").dataset.status).toBe(
      "outside_trigger",
    );
    expect(screen.getByTestId("change-terms").textContent).toContain("V18");
  });

  it("shows why an unrecorded amendment text was not read", async () => {
    await openWorkbench();

    fireEvent.click(screen.getByRole("button", { name: "Paste another" }));
    fireEvent.change(screen.getByLabelText("Amendment text"), {
      target: { value: "Amendment to R1. The classification has changed." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Load amendment" }));

    const issues = await screen.findByTestId("amendment-issues");
    expect(issues.textContent).toContain("unsupported_fixture");
    expect(screen.getByTestId("gate-reason").textContent).toBe(
      "Amendment not read",
    );
  });

  it("shows a contradiction when the stored result no longer supports the discharge", async () => {
    await openWorkbench();

    const maya = screen.getByTestId("review-F17-P2-review_discharge");
    fireEvent.click(within(maya).getByRole("button", { name: "R2" }));
    const versions = await screen.findByTestId("record-versions");
    fireEvent.click(
      within(versions).getByRole("button", { name: "Testing declined" }),
    );

    await waitFor(() => {
      expect(
        within(screen.getByTestId("review-F17-P2-manual_review")).getByTestId("route-label")
          .textContent,
      ).toBe("Manual review");
    });
    expect(screen.getByTestId("review-F17-P2-manual_review").textContent).toContain(
      "the stored result says not_tested",
    );
    await waitFor(() => {
      expect(screen.getByTestId("document-text").textContent).toContain(
        "was declined by the patient",
      );
    });
  });

  it("shows a missing HCM plan when the discharge names another service", async () => {
    await openWorkbench();

    const maya = screen.getByTestId("review-F17-P2-review_discharge");
    fireEvent.click(within(maya).getByRole("button", { name: "R3" }));
    const versions = await screen.findByTestId("record-versions");
    fireEvent.click(
      within(versions).getByRole("button", { name: "Orthopedics discharge" }),
    );

    await waitFor(() => {
      expect(
        within(screen.getByTestId("review-F17-P2-missing_evidence")).getByTestId("route-label")
          .textContent,
      ).toBe("Request evidence");
    });
    expect(screen.getByTestId("review-F17-P2-missing_evidence").textContent).toContain(
      "names no HCM plan",
    );
  });

  it("keeps a missing discharge reason visible and never reads as a diagnosis", async () => {
    await openWorkbench();

    const maya = screen.getByTestId("review-F17-P2-review_discharge");
    fireEvent.click(within(maya).getByRole("button", { name: "R3" }));
    const versions = await screen.findByTestId("record-versions");
    fireEvent.click(
      within(versions).getByRole("button", { name: "No reason documented" }),
    );

    await waitFor(() => {
      expect(
        within(screen.getByTestId("review-F17-P2-missing_evidence")).getByTestId(
          "route-label",
        ).textContent,
      ).toBe("Request evidence");
    });
    const card = screen.getByTestId("review-F17-P2-missing_evidence");
    expect(card.textContent).toContain("states no reason tied to the amended finding");
    expect(card.textContent).toContain("reliance is not documented");
    expect(document.body.textContent ?? "").not.toMatch(/diagnos/i);
  });

  it("records an assignment and keeps it after a reload", async () => {
    await openWorkbench();

    const maya = screen.getByTestId("review-F17-P2-review_discharge");
    fireEvent.click(within(maya).getByRole("button", { name: "Assign review" }));
    fireEvent.change(within(maya).getByRole("textbox", { name: "Owner" }), {
      target: { value: "Inherited heart service" },
    });
    fireEvent.click(within(maya).getByRole("button", { name: "Record decision" }));

    const task = await screen.findByTestId("task-F17-P2");
    expect(task.textContent).toContain("Inherited heart service");
    expect(within(task).getByTestId("task-decision").textContent).toBe("assign");
    expect(task.textContent).toContain("Assigned by Demo counselor");
    expect(task.textContent).toContain("Frozen evidence (4 records)");

    const posted = backend.calls.find(
      (call) => call.method === "POST" && call.path.endsWith("/reviews"),
    );
    expect(JSON.parse(posted?.body ?? "{}")).toMatchObject({
      amendment_id: "A1",
      person_id: "F17-P2",
      review_type: "review_discharge",
      owner: "Inherited heart service",
      decision: "assign",
    });

    fireEvent.click(screen.getByRole("button", { name: "Reload" }));

    await waitFor(() => {
      expect(screen.getByTestId("task-F17-P2").textContent).toContain(
        "Inherited heart service",
      );
    });
    expect(
      within(screen.getByTestId("review-F17-P2-review_discharge")).getByTestId("review-task")
        .textContent,
    ).toContain("Inherited heart service");
  });

  it("keeps an assigned review visible when the input no longer routes it", async () => {
    await openWorkbench();

    const maya = screen.getByTestId("review-F17-P2-review_discharge");
    fireEvent.click(within(maya).getByRole("button", { name: "Assign review" }));
    fireEvent.click(within(maya).getByRole("button", { name: "Record decision" }));
    await screen.findByTestId("task-F17-P2");

    fireEvent.click(screen.getByRole("button", { name: "Same gene · V18" }));

    await waitFor(() => {
      expect(screen.getByTestId("gate-verdict").dataset.status).toBe(
        "outside_trigger",
      );
    });
    expect(screen.getByTestId("kept-assignments")).toBeTruthy();
    expect(screen.getByTestId("worklist-count").textContent).toBe("1 relative");
    const kept = screen.getByTestId("review-F17-P2-review_discharge");
    expect(within(kept).getByTestId("review-reason").textContent).toContain(
      "stays open",
    );
    expect(within(kept).getByTestId("review-task").textContent).toContain(
      "Inherited heart service",
    );
  });

  it("shows one family at a time", async () => {
    await openWorkbench();

    fireEvent.click(screen.getByRole("button", { name: "F71 · isolation" }));

    await screen.findByTestId("no-amendment");
    expect(screen.getByTestId("worklist-count").textContent).toBe("0 relatives");
    expect(screen.queryByTestId("review-F17-P2-review_discharge")).toBeNull();
    const tree = screen.getByTestId("family-tree");
    expect(
      within(tree).getByRole("button", { name: "Isolation relative, No claim in record" }),
    ).toBeTruthy();
  });

  it("uploads a family bundle and opens its roster", async () => {
    await openWorkbench();
    const bundle = {
      family_id: "F99",
      people: [
        { person_id: "F99-P1", display_name: "Nova" },
        { person_id: "F99-P2", display_name: "Rune" },
      ],
      links: [
        {
          person_id: "F99-P2",
          relative_person_id: "F99-P1",
          relationship: "child_of",
        },
      ],
      documents: [],
      amendments: [],
    };
    const file = uploadFile(JSON.stringify(bundle), "f99.json");

    fireEvent.change(screen.getByTestId("family-file"), {
      target: { files: [file] },
    });

    expect(await screen.findByRole("button", { name: "F99" })).toBeTruthy();
    await waitFor(() => {
      expect(screen.getByTestId("people-count").textContent).toBe("2 people");
    });
    const tree = screen.getByTestId("family-tree");
    expect(within(tree).getByRole("button", { name: /Nova/ })).toBeTruthy();
    expect(screen.getByTestId("no-amendment")).toBeTruthy();
  });

  it("reports a file that is not a family bundle", async () => {
    await openWorkbench();
    const file = uploadFile("not json", "broken.json");

    fireEvent.change(screen.getByTestId("family-file"), {
      target: { files: [file] },
    });

    const banner = await screen.findByTestId("upload-error");
    expect(banner.textContent).toContain("not valid JSON");
    expect(screen.getByTestId("review-F17-P2-review_discharge")).toBeTruthy();
  });

  it("reports an unavailable API instead of an empty workbench", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("network down")));

    render(<App />);

    expect(await screen.findByTestId("api-unavailable")).toBeTruthy();
    expect(await screen.findByTestId("workbench-unavailable")).toBeTruthy();
  });

  it("shows a degraded database instead of calling the API unavailable", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 503,
        json: async () => ({
          status: "degraded",
          service: "kinrecall-api",
          version: "0.1.0",
          database: "error",
        }),
      }),
    );

    render(<App />);

    await waitFor(() => {
      expect(screen.getByTestId("health-status").textContent).toBe("degraded");
    });
    expect(screen.getByTestId("health-database").textContent).toBe("error");
  });

  it("rejects a malformed health body", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        json: async () => ({ status: "unknown" }),
      }),
    );

    render(<App />);

    expect(await screen.findByTestId("api-unavailable")).toBeTruthy();
  });

  it("opens the compact evaluation view and marks unavailable measures", async () => {
    await openWorkbench();

    fireEvent.click(screen.getByRole("button", { name: "Evaluation" }));

    await screen.findByTestId("results-challenge");
    expect(screen.getByTestId("eval-model").textContent).toContain("test-model");
    expect(
      screen.getByTestId("split-flag-challenge-reused_after_tuning").textContent,
    ).toContain("reused after tuning");
    expect(screen.getByTestId("result-row-model-challenge").textContent).toContain(
      "9/18",
    );
    expect(screen.getByTestId("latency-model-challenge").textContent).toContain(
      "4.4 s",
    );
    expect(screen.getByTestId("tokens-model-challenge").textContent).toContain(
      "14,712",
    );
    expect(screen.getByTestId("cost-model-challenge").textContent).toContain(
      "unavailable",
    );
    expect(screen.getByTestId("cost-model-challenge").textContent).not.toContain(
      "$0",
    );
    expect(screen.getByTestId("tokens-kinrecall-challenge").textContent).toContain(
      "unavailable",
    );
    expect(screen.getByTestId("errors-model-challenge").textContent).toBe("1");
  });

  it("shows paired changes and opens an inspectable failure", async () => {
    await openWorkbench();

    fireEvent.click(screen.getByRole("button", { name: "Evaluation" }));
    const pair = await screen.findByTestId("pair-K219-K359");
    expect(within(pair).getAllByText("K219").length).toBeGreaterThan(0);
    expect(within(pair).getAllByText("review_discharge").length).toBeGreaterThan(0);

    const failure = screen.getByTestId("failure-challenge-K219-P125");
    fireEvent.click(failure.querySelector("summary") as HTMLElement);

    await waitFor(() => {
      expect(failure.textContent).toContain("MYBPC3 MOCK-3109 was not detected");
    });
    expect(failure.textContent).toContain("invalid_response: reply repeats a person");
    expect(failure.textContent).toContain("We revise report D74929");
  });
});
