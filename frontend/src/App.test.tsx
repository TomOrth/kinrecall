import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import App from "./App";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("App", () => {
  it("renders the health status and database", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({
      status: 200,
      json: async () => ({
        status: "ok",
        service: "kinrecall-api",
        version: "0.1.0",
        database: "ok",
      }),
    }));

    render(<App />);

    expect((await screen.findByTestId("health-status")).textContent).toBe("ok");
    expect(screen.getByTestId("health-database").textContent).toBe("ok");
  });

  it("renders the unavailable message when the API fails", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("network down")));

    render(<App />);

    expect(await screen.findByTestId("api-unavailable")).toBeTruthy();
  });

  it("renders the unavailable message when the health body is malformed", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({
      status: 200,
      json: async () => ({ status: "unknown" }),
    }));

    render(<App />);

    expect(await screen.findByTestId("api-unavailable")).toBeTruthy();
  });
});
