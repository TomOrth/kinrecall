import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

import App from "./App";
import { AmendmentPane } from "./components/AmendmentPane";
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
  it("shows a rejected plan on the affected relative only", async () => {
    vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
      const response = await backend.fetch(input, init);
      if (!String(input).endsWith("/previews")) return response;
      const data = await response.json();
      data.reviews[0].route = "manual_review";
      data.reviews[0].issues = [{
        code: "unsupported_claim", field: "plan", record_id: "R3",
        detail: "The quoted text does not support the plan.",
      }];
      return { ...response, json: async () => data };
    });
    render(<App />);
    const notes = await screen.findByTestId("review-issues-F17-P2-manual_review");
    expect(notes.textContent).toContain("R3");
    expect(notes.textContent).toContain("does not support the plan");
    expect(screen.getAllByText("unsupported_claim")).toHaveLength(1);
  });

  it("marks the parent as the source and shows the routed relatives", async () => {
    await openWorkbench();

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
    expect(screen.getByTestId("source-location").textContent).toContain(
      "seed/f17#R3",
    );
    expect(screen.getByTestId("quote-locators").textContent).toContain(
      "paragraph 1",
    );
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
    expect(issues.textContent).toContain("Input not read as a typed event");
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

  it("shows the new recommendation beside an assignment made before a record replacement", async () => {
    await openWorkbench();

    const maya = screen.getByTestId("review-F17-P2-review_discharge");
    fireEvent.click(within(maya).getByRole("button", { name: "Assign review" }));
    fireEvent.change(within(maya).getByRole("textbox", { name: "Owner" }), {
      target: { value: "Inherited heart service" },
    });
    fireEvent.click(within(maya).getByRole("button", { name: "Record decision" }));
    await screen.findByTestId("task-F17-P2");

    fireEvent.click(within(maya).getByRole("button", { name: "R2" }));
    const versions = await screen.findByTestId("record-versions");
    fireEvent.click(
      within(versions).getByRole("button", { name: "Testing declined" }),
    );

    const current = await screen.findByTestId("review-F17-P2-manual_review");
    expect(current.dataset.historical).toBe("false");
    expect(within(current).getByTestId("review-reason").textContent).toContain(
      "not_tested",
    );
    expect(within(current).queryByTestId("review-task")).toBeNull();
    expect(within(current).getByRole("button", { name: "Assign review" })).toBeTruthy();

    const historicalSection = screen.getByTestId("historical-assignments");
    const historical = within(historicalSection).getByTestId(
      "review-F17-P2-review_discharge",
    );
    expect(historical.dataset.historical).toBe("true");
    expect(within(historical).getByTestId("review-task").textContent).toContain(
      "Inherited heart service",
    );
    expect(screen.getByTestId("worklist-count").textContent).toBe("3 relatives");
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

  it("keeps the selected family when an assignment finishes after a switch", async () => {
    await openWorkbench();
    const held = backend.hold("POST", "/api/families/F17/reviews");
    const maya = screen.getByTestId("review-F17-P2-review_discharge");
    fireEvent.click(within(maya).getByRole("button", { name: "Assign review" }));
    fireEvent.click(within(maya).getByRole("button", { name: "Record decision" }));
    await waitFor(() => {
      expect(
        backend.calls.some(
          (call) =>
            call.method === "POST" &&
            call.path === "/api/families/F17/reviews",
        ),
      ).toBe(true);
    });

    fireEvent.click(screen.getByRole("button", { name: "F71 · isolation" }));
    await screen.findByTestId("no-amendment");
    const f17Reads = backend.calls.filter(
      (call) =>
        call.method === "GET" &&
        call.path === "/api/families/F17/roster",
    ).length;

    held.release();
    await waitFor(() => {
      expect(backend.state.tasks).toHaveLength(1);
    });
    await new Promise((resolve) => setTimeout(resolve, 20));

    expect(
      backend.calls.filter(
        (call) =>
          call.method === "GET" &&
          call.path === "/api/families/F17/roster",
      ).length,
    ).toBe(f17Reads);
    expect(
      screen
        .getByRole("button", { name: "F71 · isolation" })
        .getAttribute("aria-pressed"),
    ).toBe("true");
    expect(screen.getByTestId("no-amendment")).toBeTruthy();
    expect(screen.getByTestId("family-tree").textContent).toContain(
      "Isolation relative",
    );
    expect(screen.queryByTestId("review-F17-P2-review_discharge")).toBeNull();
    expect(screen.queryByTestId("review-F17-P2-manual_review")).toBeNull();
  });

  it("refreshes the family when an assignment finishes after switching away and back", async () => {
    await openWorkbench();
    const held = backend.hold("POST", "/api/families/F17/reviews");
    const maya = screen.getByTestId("review-F17-P2-review_discharge");
    fireEvent.click(within(maya).getByRole("button", { name: "Assign review" }));
    fireEvent.click(within(maya).getByRole("button", { name: "Record decision" }));
    await waitFor(() => {
      expect(
        backend.calls.some(
          (call) =>
            call.method === "POST" &&
            call.path === "/api/families/F17/reviews",
        ),
      ).toBe(true);
    });

    fireEvent.click(screen.getByRole("button", { name: "F71 · isolation" }));
    await screen.findByTestId("no-amendment");
    fireEvent.click(screen.getByRole("button", { name: "F17 · case family" }));
    await screen.findByTestId("review-F17-P2-review_discharge");

    held.release();
    await waitFor(() => {
      expect(backend.state.tasks).toHaveLength(1);
    });

    const refreshed = await screen.findByTestId(
      "review-F17-P2-review_discharge",
    );
    await waitFor(() => {
      expect(within(refreshed).getByTestId("review-task").textContent).toContain(
        "Inherited heart service",
      );
    });
    expect(
      within(refreshed).queryByRole("button", { name: "Assign review" }),
    ).toBeNull();
    expect(
      within(refreshed).getByRole("button", { name: "Change decision" }),
    ).toBeTruthy();
  });

  it("keeps the selected family when a record replacement finishes after a switch", async () => {
    await openWorkbench();
    const maya = screen.getByTestId("review-F17-P2-review_discharge");
    fireEvent.click(within(maya).getByRole("button", { name: "R2" }));
    const versions = await screen.findByTestId("record-versions");
    const held = backend.hold(
      "PUT",
      "/api/families/F17/documents/R2/text",
    );
    fireEvent.click(
      within(versions).getByRole("button", { name: "Testing declined" }),
    );
    await waitFor(() => {
      expect(
        backend.calls.some(
          (call) =>
            call.method === "PUT" &&
            call.path === "/api/families/F17/documents/R2/text",
        ),
      ).toBe(true);
    });

    fireEvent.click(screen.getByRole("button", { name: "F71 · isolation" }));
    await screen.findByTestId("no-amendment");
    const f17Reads = backend.calls.filter(
      (call) =>
        call.method === "GET" &&
        call.path === "/api/families/F17/roster",
    ).length;

    held.release();
    await waitFor(() => {
      expect(backend.state.reports.R2).toContain("declined");
    });
    await new Promise((resolve) => setTimeout(resolve, 20));

    expect(
      backend.calls.filter(
        (call) =>
          call.method === "GET" &&
          call.path === "/api/families/F17/roster",
      ).length,
    ).toBe(f17Reads);
    expect(
      screen
        .getByRole("button", { name: "F71 · isolation" })
        .getAttribute("aria-pressed"),
    ).toBe("true");
    expect(screen.getByTestId("no-amendment")).toBeTruthy();
    expect(screen.getByTestId("family-tree").textContent).toContain(
      "Isolation relative",
    );
    expect(screen.queryByTestId("review-F17-P2-review_discharge")).toBeNull();
    expect(screen.queryByTestId("review-F17-P2-manual_review")).toBeNull();
  });

  it("keeps the selected family when a new-family import finishes after a switch", async () => {
    await openWorkbench();
    const bundle = {
      family_id: "F99",
      people: [{ person_id: "F99-P1", display_name: "Nova" }],
      links: [],
      documents: [],
      amendments: [],
    };
    const held = backend.hold("POST", "/api/families/F99/import");
    fireEvent.change(screen.getByTestId("family-file"), {
      target: {
        files: [uploadFile(JSON.stringify(bundle), "f99.json")],
      },
    });
    await waitFor(() => {
      expect(
        backend.calls.some(
          (call) =>
            call.method === "POST" &&
            call.path === "/api/families/F99/import",
        ),
      ).toBe(true);
    });

    fireEvent.click(screen.getByRole("button", { name: "F71 · isolation" }));
    await screen.findByTestId("no-amendment");

    held.release();
    await waitFor(() => {
      expect(backend.state.families).toContain("F99");
    });
    await new Promise((resolve) => setTimeout(resolve, 20));

    expect(await screen.findByRole("button", { name: "F99" })).toBeTruthy();
    expect(
      screen
        .getByRole("button", { name: "F71 · isolation" })
        .getAttribute("aria-pressed"),
    ).toBe("true");
    expect(screen.getByTestId("no-amendment")).toBeTruthy();
    expect(screen.getByTestId("family-tree").textContent).toContain(
      "Isolation relative",
    );
    expect(
      backend.calls.some(
        (call) => call.path === "/api/families/F99/roster",
      ),
    ).toBe(false);
  });

  it("keeps the selected family when an active-family reimport finishes after a switch", async () => {
    await openWorkbench();
    const bundle = {
      family_id: "F17",
      people: [{ person_id: "F17-P1", display_name: "Changed parent" }],
      links: [],
      documents: [],
      amendments: [],
    };
    const held = backend.hold("POST", "/api/families/F17/import");
    fireEvent.change(screen.getByTestId("family-file"), {
      target: {
        files: [uploadFile(JSON.stringify(bundle), "f17.json")],
      },
    });
    await waitFor(() => {
      expect(
        backend.calls.some(
          (call) =>
            call.method === "POST" &&
            call.path === "/api/families/F17/import",
        ),
      ).toBe(true);
    });

    fireEvent.click(screen.getByRole("button", { name: "F71 · isolation" }));
    await screen.findByTestId("no-amendment");
    const f17Reads = backend.calls.filter(
      (call) =>
        call.method === "GET" &&
        call.path === "/api/families/F17/roster",
    ).length;

    held.release();
    await waitFor(() => {
      expect(backend.state.bundles.F17).toBeDefined();
    });
    await new Promise((resolve) => setTimeout(resolve, 20));

    expect(
      backend.calls.filter(
        (call) =>
          call.method === "GET" &&
          call.path === "/api/families/F17/roster",
      ).length,
    ).toBe(f17Reads);
    expect(
      screen
        .getByRole("button", { name: "F71 · isolation" })
        .getAttribute("aria-pressed"),
    ).toBe("true");
    expect(screen.getByTestId("no-amendment")).toBeTruthy();
    expect(screen.getByTestId("family-tree").textContent).toContain(
      "Isolation relative",
    );
    expect(screen.queryByText("Changed parent")).toBeNull();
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

  it("reloads the active family and its selected evidence after a reimport", async () => {
    await openWorkbench();
    const bundle = (text: string, people: Record<string, string>[]) => ({
      family_id: "F99",
      people,
      links: [
        {
          person_id: "F99-P2",
          relative_person_id: "F99-P1",
          relationship: "child_of",
        },
      ],
      documents: [
        {
          document_id: "R91",
          person_id: "F99-P2",
          document_type: "lab_report",
          document_date: "2019-03-05",
          original_text: text,
          source_location: "upload/f99#R91",
          laboratory_id: "LAB-HCM-01",
        },
      ],
      amendments: [],
    });
    const people = [
      { person_id: "F99-P1", display_name: "Nova" },
      { person_id: "F99-P2", display_name: "Rune" },
    ];

    fireEvent.change(screen.getByTestId("family-file"), {
      target: {
        files: [uploadFile(JSON.stringify(bundle("Original wording for R91.", people)), "f99.json")],
      },
    });
    await waitFor(() => {
      expect(screen.getByTestId("people-count").textContent).toBe("2 people");
    });
    fireEvent.click(
      within(screen.getByTestId("family-tree")).getByRole("button", { name: /Rune/ }),
    );
    await waitFor(() => {
      expect(screen.getByTestId("document-text").textContent).toContain(
        "Original wording for R91.",
      );
    });

    const updatedPeople = [
      ...people,
      { person_id: "F99-P3", display_name: "Sable" },
    ];
    fireEvent.change(screen.getByTestId("family-file"), {
      target: {
        files: [
          uploadFile(
            JSON.stringify(bundle("Updated wording for R91.", updatedPeople)),
            "f99.json",
          ),
        ],
      },
    });

    await waitFor(() => {
      expect(screen.getByTestId("people-count").textContent).toBe("3 people");
    });
    await waitFor(() => {
      expect(screen.getByTestId("document-text").textContent).toContain(
        "Updated wording for R91.",
      );
    });
  });

  it("offers a selector when a family bundle has more than one amendment", async () => {
    await openWorkbench();
    const bundle = {
      family_id: "F99",
      people: [{ person_id: "F99-P1", display_name: "Nova" }],
      links: [],
      documents: [],
      amendments: [
        {
          amendment_id: "A91",
          names_report_id: null,
          status: "staged",
          document_date: "2026-12-14",
          original_text: "First amendment wording.",
          source_location: "upload/f99#A91",
          laboratory_id: "LAB-HCM-01",
        },
        {
          amendment_id: "A92",
          names_report_id: null,
          status: "staged",
          document_date: "2026-12-15",
          original_text: "Second amendment wording.",
          source_location: "upload/f99#A92",
          laboratory_id: "LAB-HCM-01",
        },
      ],
    };
    fireEvent.change(screen.getByTestId("family-file"), {
      target: {
        files: [uploadFile(JSON.stringify(bundle), "f99.json")],
      },
    });

    const selector = await screen.findByTestId("amendment-selector");
    expect(within(selector).getByRole("button", { name: "A91" })).toBeTruthy();
    expect(within(selector).getByRole("button", { name: "A92" })).toBeTruthy();
    expect(screen.getByTestId("amendment-text").textContent).toContain(
      "First amendment wording.",
    );

    fireEvent.click(within(selector).getByRole("button", { name: "A92" }));

    await waitFor(() => {
      expect(screen.getByTestId("amendment-text").textContent).toContain(
        "Second amendment wording.",
      );
    });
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

  it("calls issues on a read input extraction notes, not an unread input", () => {
    render(
      <AmendmentPane
        amendment={{
          amendmentId: "A1",
          familyId: "F17",
          namesReportId: "R1",
          status: "staged",
          documentDate: "2026-12-14",
          sourceLocation: "seed/f17#A1",
          laboratoryId: "LAB-HCM-01",
          originalText: "Amendment text.",
        }}
        amendments={[]}
        versions={[]}
        issues={[
          {
            code: "unsupported_claim",
            recordId: "R1",
            field: "test_result",
            detail: 'no surviving quote states test_result "not_tested"',
          },
        ]}
        unread={false}
        busy={false}
        onSelectAmendment={() => {}}
        onReplaceText={() => {}}
      />,
    );

    const notes = screen.getByTestId("amendment-issues");
    expect(notes.textContent).toContain("Extraction notes");
    expect(notes.textContent).not.toContain("Input not read as a typed event");
  });

  it("invites the counselor to load data when no family is stored", async () => {
    backend.state.families = [];
    render(<App />);

    const empty = await screen.findByTestId("no-families");
    expect(empty.textContent).toContain("No family data loaded");
    expect(screen.queryByTestId("workbench-unavailable")).toBeNull();
    expect(screen.queryByTestId("action-error")).toBeNull();
    expect(
      backend.calls.some((call) => call.path === "/api/families/F17/roster"),
    ).toBe(false);

    const bundle = {
      family_id: "F99",
      people: [{ person_id: "F99-P1", display_name: "Nova" }],
      links: [],
      documents: [],
      amendments: [],
    };
    fireEvent.change(screen.getByTestId("family-file"), {
      target: { files: [uploadFile(JSON.stringify(bundle), "f99.json")] },
    });

    await waitFor(() => {
      expect(screen.getByTestId("people-count").textContent).toBe("1 person");
    });
    expect(screen.queryByTestId("no-families")).toBeNull();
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
    expect(screen.getByTestId("evidence-kinrecall-challenge").textContent).toBe(
      "18/18",
    );
    expect(screen.getByTestId("unsupported-kinrecall-challenge").textContent).toBe(
      "0/38",
    );
    expect(screen.getByTestId("cross-family-kinrecall-challenge").textContent).toBe(
      "0/38",
    );
    expect(screen.getByTestId("duplicates-kinrecall-challenge").textContent).toBe(
      "0 of 12",
    );
    expect(screen.getByTestId("latency-kinrecall-challenge").textContent).toContain(
      "upload to preview",
    );
    expect(screen.getByTestId("latency-model-challenge").textContent).toContain(
      "one model call",
    );
    expect(screen.getByTestId("operational-challenge").textContent).toContain(
      "0",
    );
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
