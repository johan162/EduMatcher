// @vitest-environment jsdom
/**
 * Explorer (AG12, design §9.3): episodes first, raw records one toggle away
 * with the same scope, censoring shown as context (§11.2 scenario 3),
 * unknown topics and enums highlighted, the causal graph's recorded and
 * inferred links, and a Pivot whose every cell drills to its rows.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import type { AnalysisT, EpisodeDetailT, EpisodePageT, GraphT } from "@/api/schemas";
import { useAuthStore } from "@/store/useAuthStore";
import { useSnapshotStore } from "@/store/useSnapshotStore";
import { currentPath, example, renderApp, signIn, snapshotExample, stubApi, type ApiStub } from "./helpers";

const SID = "s-3f1c9a07be52d4e6a810";

function page(change: (p: EpisodePageT) => void = () => {}): EpisodePageT {
  const body = example<EpisodePageT>("/api/v1/audit/episodes");
  change(body);
  return body;
}

function detail(): EpisodeDetailT {
  return example<EpisodeDetailT>("/api/v1/audit/episodes/{episode_id}");
}

function api(extra: Record<string, unknown> = {}): ApiStub {
  const d = detail();
  return stubApi({
    "/api/v1/audit/collections": example("/api/v1/audit/collections"),
    [`/api/v1/audit/snapshots/${SID}`]: snapshotExample(),
    "/api/v1/audit/findings": example("/api/v1/audit/findings"),
    "/api/v1/audit/episodes": page(),
    [`/api/v1/audit/episodes/${page().episodes[0]!.id}`]: { ...d, episode: page().episodes[0] },
    "/api/v1/audit/graph": example("/api/v1/audit/graph"),
    "POST /api/v1/audit/analyze": example("/api/v1/audit/analyze", "post"),
    "/api/v1/audit/events": example("/api/v1/audit/events"),
    ...extra,
  });
}

function param(name: string): string | null {
  return new URL(currentPath(), "http://gui.test").searchParams.get(name);
}

async function open(path = "/explorer"): Promise<HTMLElement> {
  renderApp(path);
  return screen.findByRole("region", { name: "Explorer" });
}

beforeEach(() => {
  useAuthStore.getState().logout();
  signIn();
  useSnapshotStore.getState().select("world", SID);
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Explorer", () => {
  it("lists the replay's episodes with its summary, and sends the filter", async () => {
    const stub = api();
    await open();
    const table = await screen.findByRole("table", { name: "Episodes" });
    const first = page().episodes[0]!;
    expect(within(table).getAllByRole("row")[1]!.textContent).toContain(first.summary);
    const input = screen.getByLabelText("Filter episodes");
    fireEvent.change(input, { target: { value: "kind:order gateway:TRADER01" } });
    fireEvent.submit(input.closest("form")!);
    await waitFor(() => expect(param("q")).toBe("kind:order gateway:TRADER01"));
    await waitFor(() =>
      expect(
        stub.calls("/api/v1/audit/episodes").some((r) => new URL(r.url, "http://gui.test").searchParams.get("q") === "kind:order gateway:TRADER01"),  // prettier-ignore
      ).toBe(true),
    );
  });

  it("a window that cuts an episode shows it as cut, not as a violation", async () => {
    api({
      "/api/v1/audit/episodes": page((p) => {
        p.episodes[0] = { ...p.episodes[0]!, start_censored: true, end_censored: true, findings: 0, worst: null };
        p.window = { from_ns: "1781506815001000001", to_ns: "1781506819001000000" };
      }),
    });
    await open("/explorer?from=1781506815001000001&to=1781506819001000000");
    const row = within(await screen.findByRole("table", { name: "Episodes" })).getAllByRole("row")[1]!;
    expect(row.textContent).toContain("began before the window");
    expect(row.textContent).toContain("continues after the window");
    expect(row.textContent).toContain(page().episodes[0]!.outcome);
    expect(row.textContent).not.toMatch(/violation|error/i);
    expect(screen.getByText(/Window .* \(receipt clock\)/)).toBeTruthy();
  });

  it("unknown topics and enums are highlighted, not dropped", async () => {
    const events = example<{ events: { flags: string[] }[] }>("/api/v1/audit/events");
    events.events[0]!.flags = ["UNKNOWN_TOPIC"];
    api({
      "/api/v1/audit/episodes": page((p) => (p.episodes[0] = { ...p.episodes[0]!, unknown: ["UNKNOWN_ENUM"] })),
      "/api/v1/audit/events": events,
    });
    await open();
    const row = within(await screen.findByRole("table", { name: "Episodes" })).getAllByRole("row")[1]!;
    expect(within(row).getByTestId("unknown").textContent).toContain("UNKNOWN_ENUM");
    fireEvent.click(screen.getByRole("tab", { name: "Raw" }));
    const raw = await screen.findByRole("table", { name: "Raw records" });
    expect(within(within(raw).getAllByRole("row")[1]!).getByTestId("unknown").textContent).toContain("UNKNOWN_TOPIC");
  });

  it("the Raw toggle keeps the scope and names what raw records cannot have", async () => {
    const stub = api({
      "/api/v1/audit/episodes": page((p) => {
        p.raw = { q: "gateway:TRADER01 time<2026-06-15T07:00:20Z", dropped: ["kind:order"] };
      }),
    });
    await open("/explorer?q=kind:order%20gateway:TRADER01&to=1781506820000000000");
    fireEvent.click(await screen.findByRole("tab", { name: "Raw" }));
    await screen.findByRole("table", { name: "Raw records" });
    expect(param("q")).toBe("kind:order gateway:TRADER01");
    expect(param("to")).toBe("1781506820000000000");
    const asked = stub.calls("/api/v1/audit/events").map((r) => new URL(r.url, "http://gui.test").searchParams.get("q"));
    expect(asked).toContain("gateway:TRADER01 time<2026-06-15T07:00:20Z");
    expect(screen.getByTestId("raw-scope").textContent).toContain("kind:order");
    fireEvent.click(screen.getByRole("tab", { name: "Episodes" }));
    expect(await screen.findByRole("table", { name: "Episodes" })).toBeTruthy();
    expect(param("q")).toBe("kind:order gateway:TRADER01");
  });

  it("a row opens the drawer; Causality labels recorded and inferred links, and can hide inferred ones", async () => {
    const graph = example<GraphT>("/api/v1/audit/graph");
    const [a, b] = graph.nodes as [GraphT["nodes"][number], GraphT["nodes"][number]];
    graph.edges = [
      { from: a.id, to: b.id, relation: "caused", confidence: "RECORDED", evidence: "causation_id", recorded: true },
      { from: b.id, to: a.id, relation: "follows", confidence: "CERTAIN", evidence: "same order id", recorded: false },
    ];
    const stub = api({ "/api/v1/audit/graph": graph });
    await open();
    const row = within(await screen.findByRole("table", { name: "Episodes" })).getAllByRole("row")[1]!;
    fireEvent.click(within(row).getByRole("button"));
    const id = page().episodes[0]!.id;
    await waitFor(() => expect(param("episode")).toBe(String(id)));
    const drawer = await screen.findByRole("dialog");
    fireEvent.click(within(drawer).getByRole("tab", { name: "Causality" }));
    const links = await within(drawer).findByRole("list", { name: "Links" });
    expect(links.textContent).toContain("recorded");
    expect(links.textContent).toContain("inferred (CERTAIN)");
    fireEvent.click(within(drawer).getByLabelText("Recorded links only"));
    await waitFor(() =>
      expect(stub.calls("/api/v1/audit/graph").some((r) => r.url.includes("recorded_only=true"))).toBe(true),
    );
    expect(stub.calls("/api/v1/audit/graph")[0]!.url).toContain(`root=${id}`);
    expect(stub.calls("/api/v1/audit/graph")[0]!.url).toContain("depth=1");
  });

  it("the drawer's Checks and Raw evidence are the episode's own", async () => {
    api();
    await open(`/explorer?episode=${page().episodes[0]!.id}&dtab=checks`);
    const drawer = await screen.findByRole("dialog");
    const finding = (await within(drawer).findByText("TERMINAL_MISSING")).closest("li")!;
    expect(finding.textContent).toContain("consistency lane");
    fireEvent.click(within(drawer).getByRole("tab", { name: "Raw evidence" }));
    expect(await within(drawer).findByText(detail().events[0]!.topic)).toBeTruthy();
  });

  it("every Pivot cell drills to its rows", async () => {
    const analysis = example<AnalysisT>("/api/v1/audit/analyze", "post");
    const stub = api();
    await open("/explorer?tab=pivot");
    const table = await screen.findByRole("table", { name: "Pivot" });
    const posted = stub.calls("/api/v1/audit/analyze")[0]!.body as Record<string, unknown>;
    expect(posted).toEqual({ snapshot_id: SID, measure: "owner_cancel_rate", dimensions: ["gateway", "phase"] });
    const cell = analysis.cells[0]!;
    expect(screen.getByTestId("pivot-definition").textContent).toContain(analysis.measure.definition);
    fireEvent.click(within(table).getAllByRole("button", { name: /Show the \d+ rows/ })[0]!);
    // The drill lands on Episodes (the default tab) with the cell's filter.
    await waitFor(() => expect(param("q")).toBe(cell.drill!.q));
    expect(param("tab")).toBeNull();
    expect(await screen.findByRole("table", { name: "Episodes" })).toBeTruthy();
  });
});
