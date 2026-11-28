// @vitest-environment jsdom
/**
 * Integrity & Coverage (AG11, design §9.7, §2.2): the four kinds of
 * confidence shown separately, a failed check never called verified, the
 * gap map's scope, re-run eligibility's earliest missing prerequisite, and
 * an open view that a newer read model never moves.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import type { CoverageT, JobT } from "@/api/schemas";
import { useAuthStore } from "@/store/useAuthStore";
import { useSnapshotStore } from "@/store/useSnapshotStore";
import { currentPath, example, renderApp, signIn, snapshotExample, stubApi, type ApiStub } from "./helpers";

const SID = "s-3f1c9a07be52d4e6a810";
const COVERAGE = `/api/v1/audit/snapshots/${SID}/coverage`;

function coverage(change: (c: CoverageT) => void = () => {}): CoverageT {
  const body = example<CoverageT>("/api/v1/audit/snapshots/{snapshot_id}/coverage");
  change(body);
  return body;
}

function api(handler: unknown, extra: Record<string, unknown> = {}): ApiStub {
  return stubApi({
    "/api/v1/audit/collections": example("/api/v1/audit/collections"),
    [`/api/v1/audit/snapshots/${SID}`]: snapshotExample(),
    "/api/v1/audit/findings": example("/api/v1/audit/findings"),
    [COVERAGE]: handler,
    ...extra,
  });
}

function param(name: string): string | null {
  return new URL(currentPath(), "http://gui.test").searchParams.get(name);
}

async function open(): Promise<HTMLElement> {
  renderApp("/integrity");
  const page = await screen.findByRole("region", { name: "Integrity & Coverage" });
  await within(page).findByRole("region", { name: "Integrity" });
  return page;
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

describe("Integrity & Coverage", () => {
  it("shows the four kinds of confidence as separate sections", async () => {
    api(coverage());
    const page = await open();
    const headings = within(page).getAllByRole("heading", { level: 2 }).map((h) => h.textContent);
    for (const kind of ["Integrity", "Coverage", "Link confidence", "Behavioural strength"]) {
      expect(headings).toContain(kind);
    }
    const behaviour = within(page).getByRole("region", { name: "Behavioural strength" });
    expect(behaviour.textContent).toContain("NOT_IN_RELEASE");
    const links = within(page).getByRole("region", { name: "Link confidence" });
    expect(within(links).getByRole("row", { name: /RECORDED/ }).textContent).toContain("195");
  });

  it("a failed check is never summarised as verified", async () => {
    api(
      coverage((c) => {
        c.integrity.state = "failed";
        c.integrity.sources = { state: "failed", reason: "SOURCE_CHANGED", detail: "audit/audit-2026-06-15.1.log changed" };
      }),
    );
    const page = await open();
    const integrity = within(page).getByRole("region", { name: "Integrity" });
    expect(within(integrity).getByTestId("integrity-state").textContent).toBe("Failed");
    expect(integrity.textContent).toContain("SOURCE_CHANGED");
    expect(page.textContent).not.toMatch(/verified/i);
  });

  it("a passing chain is checked and unanchored, not verified", async () => {
    api(coverage((c) => (c.integrity.state = "checked_unanchored")));
    const page = await open();
    expect(within(page).getByTestId("integrity-state").textContent).toBe("Checked, unanchored");
    expect(page.textContent).not.toMatch(/verified/i);
  });

  it("a gap of unknown scope says so and lists every capability it affects", async () => {
    api(
      coverage((c) => {
        c.coverage.gaps = [
          { ...c.coverage.gaps[0]!, topics: null, affects: ["book", "causality", "forensics", "queue", "rerun", "stories"] },
        ];
      }),
    );
    const page = await open();
    const map = within(page).getByRole("table", { name: "Gap map" });
    const row = within(map).getAllByRole("row")[1]!;
    expect(row.textContent).toContain("unknown");
    expect(row.textContent).toContain("book, causality, forensics, queue, rerun, stories");
  });

  it("a gap of known scope names its topics", async () => {
    api(coverage());
    const map = within(await open()).getByRole("table", { name: "Gap map" });
    expect(within(map).getAllByRole("row")[1]!.textContent).toContain("order.cancelled.TRADER03 1");
  });

  it("re-run eligibility names the earliest missing prerequisite, and the request is not offered", async () => {
    api(coverage());
    const page = await open();
    const rerun = within(page).getByRole("region", { name: "Re-run and queue" });
    expect(within(rerun).getByTestId("rerun-earliest").textContent).toContain(
      "The engine-wide sequence never jumps within a run",
    );
    const request = within(rerun).getByRole("button", { name: "Request re-run" }) as HTMLButtonElement;
    expect(request.disabled).toBe(true);
    expect(request.title).toContain("engine-wide sequence");
  });

  describe("requesting a re-run (AG20)", () => {
    function eligible(c: CoverageT) {
      const e = c.eligibility["rerun"]!;
      c.eligibility["rerun"] = { ...e, eligible: true, earliest_missing: null, prerequisites: e.prerequisites.map((p) => ({ ...p, state: "met" })) };  // prettier-ignore
    }
    const job = (state: JobT["state"], extra: Partial<JobT> = {}): JobT => ({
      ...example<JobT>("/api/v1/audit/jobs/{job_id}"),
      job_id: "j-rerun",
      kind: "rerun",
      state,
      result_id: state === "succeeded" ? "j-rerun" : null,
      ...extra,
    });
    function rerunApi(final: JobT, content: Record<string, unknown> | null) {
      return api(coverage(eligible), {
        "POST /api/v1/audit/jobs": job("queued"),
        "/api/v1/audit/jobs/j-rerun": final,
        ...(content
          ? { "/api/v1/audit/results/j-rerun": { job_id: "j-rerun", kind: "rerun", snapshot_id: SID, finished_at: null, content } }  // prettier-ignore
          : {}),
      });
    }
    const agree = {
      verdict: "agree",
      checks: { E1: { count: 0, samples: [] }, E2: { count: 0, samples: [] }, E4: { count: 0, samples: [] } },
      commands: 63,
      first_divergence: null,
      diverged_at_end: [],
      book: { checked: true, reason: null },
      versions: { run: "0.84.2", rerun: "0.85.2 (abc123)" },
      restarts: 0,
      note: "",
    };

    it("an eligible snapshot's re-run is requested, followed and its verdict shown", async () => {
      const stub = rerunApi(job("succeeded"), agree);
      const rerun = within(await open()).getByRole("region", { name: "Re-run and queue" });
      const request = within(rerun).getByRole("button", { name: "Request re-run" }) as HTMLButtonElement;
      expect(request.disabled).toBe(false);
      fireEvent.click(request);
      const verdict = await within(rerun).findByTestId("rerun-verdict");
      expect(verdict.textContent).toContain("agrees with the recording");
      expect(verdict.textContent).toContain("63 commands");
      expect(verdict.textContent).toContain("0.84.2");
      expect(verdict.textContent).toContain("persisted book compared");
      expect(stub.calls("/api/v1/audit/jobs").map((r) => r.body)).toEqual([{ kind: "rerun", snapshot_id: SID }]);
    });

    it("a re-run that differs names its first divergence", async () => {
      rerunApi(job("succeeded"), {
        ...agree,
        verdict: "differ",
        checks: { ...agree.checks, E2: { count: 1, samples: [] } },
        first_divergence: { step: 40, ts: "2026-06-15T07:00:31.001+00:00", check: "E2", symbols: ["AAA"], sample: {} },
      });
      const rerun = within(await open()).getByRole("region", { name: "Re-run and queue" });
      fireEvent.click(within(rerun).getByRole("button", { name: "Request re-run" }));
      const verdict = await within(rerun).findByTestId("rerun-verdict");
      expect(verdict.textContent).toContain("differs");
      expect(verdict.textContent).toContain("07:00:31.001");
      expect(verdict.textContent).toContain("AAA");
    });

    it("an unavailable re-run says why, with no verdict", async () => {
      rerunApi(job("unavailable", { reason: "SEQUENCE_GAP", detail: "eseq 165 -> 168" }), null);
      const rerun = within(await open()).getByRole("region", { name: "Re-run and queue" });
      fireEvent.click(within(rerun).getByRole("button", { name: "Request re-run" }));
      await within(rerun).findByText(/SEQUENCE_GAP/);
      expect(within(rerun).queryByTestId("rerun-verdict")).toBeNull();
    });
  });

  it("a newer read model never moves the open view: it is offered", async () => {
    let current = 1;
    const stub = api((url: URL) => {
      const asked = Number(url.searchParams.get("generation") ?? current);
      return coverage((c) => {
        c.generation = asked;
        c.index.generation = asked;
        c.current_generation = current;
      });
    });
    const page = await open();
    await waitFor(() => expect(param("generation")).toBe("1"));
    current = 2;
    fireEvent.click(within(page).getByRole("button", { name: "Check for a newer read model" }));
    const notice = await screen.findByRole("status", { name: "Newer read model" });
    expect(notice.textContent).toContain("generation 2");
    expect(within(page).getByTestId("generation").textContent).toBe("1");
    const asked = stub.calls(COVERAGE).map((r) => new URL(r.url, "http://gui.test").searchParams.get("generation"));
    expect(asked.slice(1).every((g) => g === "1")).toBe(true);
    fireEvent.click(within(notice).getByRole("button", { name: "Show generation 2" }));
    await waitFor(() => expect(param("generation")).toBe("2"));
    await waitFor(() => expect(within(page).getByTestId("generation").textContent).toBe("2"));
  });

  it("Verify now runs the verify job, then shows what it found", async () => {
    const queued = { ...example<JobT>("/api/v1/audit/jobs/{job_id}"), kind: "verify", state: "queued", job_id: "j-1111111111111111" };
    let done = false;
    const stub = api(
      () =>
        coverage((c) => {
          c.integrity.verify = done
            ? { job_id: queued.job_id, state: "succeeded", reason: null, finished_at: "2026-11-28T10:00:01.000+00:00", checked_at: "2026-11-28T10:00:01.000+00:00", changed: [], missing: [] }  // prettier-ignore
            : null;
        }),
      {
        "POST /api/v1/audit/jobs": () => new Response(JSON.stringify(queued), { status: 202 }),
        [`/api/v1/audit/jobs/${queued.job_id}`]: () => {
          done = true;
          return { ...queued, state: "succeeded", result_id: queued.job_id };
        },
      },
    );
    const page = await open();
    const integrity = within(page).getByRole("region", { name: "Integrity" });
    expect(integrity.textContent).toContain("No verify has run");
    fireEvent.click(within(integrity).getByRole("button", { name: "Verify now" }));
    await waitFor(() => expect(integrity.textContent).toContain("every pinned file matches"), { timeout: 4000 });
    expect(stub.calls("/api/v1/audit/jobs")).toEqual([
      { method: "POST", url: "/api/v1/audit/jobs", body: { kind: "verify", snapshot_id: SID } },
    ]);
  });

  it("a stale read model says why and offers a rebuild", async () => {
    const queued = { ...example<JobT>("/api/v1/audit/jobs/{job_id}"), state: "queued", job_id: "j-2222222222222222" };
    const stub = api(
      coverage((c) => {
        c.index.stale = true;
        c.index.stale_reason = "built by 0.0.1, this gateway is 0.90.0";
      }),
      {
        "POST /api/v1/audit/jobs": () => new Response(JSON.stringify(queued), { status: 202 }),
        [`/api/v1/audit/jobs/${queued.job_id}`]: queued,
      },
    );
    const page = await open();
    const model = within(page).getByRole("region", { name: "Read model" });
    expect(model.textContent).toContain("built by 0.0.1");
    fireEvent.click(within(model).getByRole("button", { name: "Rebuild" }));
    await waitFor(() =>
      expect(stub.calls("/api/v1/audit/jobs")[0]!.body).toEqual({ kind: "prepare", snapshot_id: SID, options: { force: true } }),
    );
  });
});
