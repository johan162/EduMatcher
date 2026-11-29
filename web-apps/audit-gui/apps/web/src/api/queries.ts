/**
 * Every read of the audit GUI, as TanStack Query hooks. A pinned snapshot
 * never changes, so its reads are cached for the session (`staleTime:
 * Infinity`); only the collection list is re-asked for.
 */
import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { z } from "zod";
import { apiFetch } from "@/api/apiFetch";
import {
  Activity,
  Behaviour,
  Case,
  CaseItem,
  CaseNote,
  Cases,
  Disposition,
  DispositionHistory,
  ReviewLog,
  Analysis,
  BookAt,
  Collections,
  Coverage,
  EpisodeDetail,
  EpisodePage,
  EventPage,
  FindingCard,
  FindingPage,
  Flows,
  Frames,
  Graph,
  Heatmap,
  Job,
  Lifelines,
  ParticipantDetail,
  Participants,
  Quality,
  Snapshot,
  Result,
  Story,
  Summary,
  Symbols,
  type JobT,
  type SnapshotT,
} from "@/api/schemas";
import { toTrade, type Trade } from "@/lib/flow";
import { useSnapshotStore } from "@/store/useSnapshotStore";

const V1 = "/api/v1/audit";

export const keys = {
  collections: ["audit", "collections"] as const,
  snapshot: (id: string) => ["audit", "snapshot", id] as const,
  gaps: (id: string) => ["audit", "gaps", id] as const,
  heatmap: (id: string, symbol: string, from: string | null, to: string | null) =>
    ["audit", "heatmap", id, symbol, from, to] as const,
  lifelines: (id: string, symbol: string, from: string | null, to: string | null, q: string | null) =>
    ["audit", "lifelines", id, symbol, from, to, q] as const,
  trades: (id: string, symbol: string) => ["audit", "trades", id, symbol] as const,
  story: (id: string, order: string, run: number | null) => ["audit", "story", id, order, run] as const,
  orderEvents: (id: string, order: string) => ["audit", "order-events", id, order] as const,
  job: (id: string) => ["audit", "job", id] as const,
  coverage: (id: string, generation: number | null) => ["audit", "coverage", id, generation] as const,
  episodes: (id: string, q: string | null, from: string | null, to: string | null) =>
    ["audit", "episodes", id, q, from, to] as const,
  episode: (id: string, episode: number) => ["audit", "episode", id, episode] as const,
  graph: (id: string, root: number, depth: number, recordedOnly: boolean) =>
    ["audit", "graph", id, root, depth, recordedOnly] as const,
  rawEvents: (id: string, q: string) => ["audit", "raw-events", id, q] as const,
  analysis: (id: string, body: AnalyzeBody) => ["audit", "analysis", id, body] as const,
  entityStory: (id: string, kind: string, entity: string, run: number | null) =>
    ["audit", "entity-story", id, kind, entity, run] as const,
};

/** One page of findings (lane, filter, cursor), as the Findings workspace reads them. */
export function useFindingsPage(id: string, lane: string | null, q: string | null, after: string | null) {
  return useQuery({
    queryKey: ["audit", "findings-page", id, lane, q, after] as const,
    queryFn: ({ signal }) => {
      const params = new URLSearchParams({ snapshot_id: id, limit: "50" });
      if (lane) params.set("lane", lane);
      if (q) params.set("q", q);
      if (after) params.set("after", after);
      return apiFetch(`${V1}/findings?${params}`, FindingPage, { signal });
    },
    staleTime: Infinity,
  });
}

/** A finding's evidence card, in the generation its position was read in. */
export function useFindingCard(id: string, pos: number | null, generation: number | null) {
  return useQuery({
    queryKey: ["audit", "finding-card", id, pos, generation] as const,
    queryFn: ({ signal }) => {
      const params = new URLSearchParams({ snapshot_id: id });
      if (generation !== null) params.set("generation", String(generation));
      return apiFetch(`${V1}/findings/${pos}?${params}`, FindingCard, { signal });
    },
    staleTime: Infinity,
    enabled: pos !== null,
  });
}

/** The Explorer's Pivot request (design §9.3). */
export interface AnalyzeBody {
  measure: string;
  dimensions: string[];
  q: string | null;
  from_ns: string | null;
  to_ns: string | null;
}

const PAGE = "200";

/** Episodes in opening order, a page at a time (`next_cursor`). */
export function useEpisodes(id: string, q: string | null, from: string | null, to: string | null) {
  return useInfiniteQuery({
    queryKey: keys.episodes(id, q, from, to),
    initialPageParam: null as string | null,
    queryFn: ({ pageParam, signal }) => {
      const params = new URLSearchParams({ snapshot_id: id, limit: PAGE });
      if (q) params.set("q", q);
      if (from) params.set("from", from);
      if (to) params.set("to", to);
      if (pageParam) params.set("after", pageParam);
      return apiFetch(`${V1}/episodes?${params}`, EpisodePage, { signal });
    },
    getNextPageParam: (last) => last.next_cursor,
    staleTime: Infinity,
  });
}

/** Raw records with the Explorer's scope (the `raw.q` an episodes page gives). */
export function useRawEvents(id: string, q: string | null) {
  return useInfiniteQuery({
    queryKey: keys.rawEvents(id, q ?? ""),
    initialPageParam: null as string | null,
    queryFn: ({ pageParam, signal }) => {
      const params = new URLSearchParams({ snapshot_id: id, limit: PAGE });
      if (q) params.set("q", q);
      if (pageParam) params.set("after", pageParam);
      return apiFetch(`${V1}/events?${params}`, EventPage, { signal });
    },
    getNextPageParam: (last) => last.next_cursor,
    staleTime: Infinity,
    enabled: q !== null,
  });
}

export function useEpisode(id: string, episode: number | null) {
  return useQuery({
    queryKey: keys.episode(id, episode ?? -1),
    queryFn: ({ signal }) => apiFetch(`${V1}/episodes/${episode}?snapshot_id=${encodeURIComponent(id)}`, EpisodeDetail, { signal }),  // prettier-ignore
    staleTime: Infinity,
    enabled: episode !== null,
  });
}

export function useGraph(id: string, root: number | null, depth: number, recordedOnly: boolean) {
  return useQuery({
    queryKey: keys.graph(id, root ?? -1, depth, recordedOnly),
    queryFn: ({ signal }) => {
      const params = new URLSearchParams({ snapshot_id: id, root: String(root), depth: String(depth) });
      if (recordedOnly) params.set("recorded_only", "true");
      return apiFetch(`${V1}/graph?${params}`, Graph, { signal });
    },
    staleTime: Infinity,
    enabled: root !== null,
  });
}

/** Any entity's story (an order's is `useOrderStory`). */
export function useEntityStory(id: string, kind: string | null, entity: string, run: number | null) {
  return useQuery({
    queryKey: keys.entityStory(id, kind ?? "", entity, run),
    queryFn: ({ signal }) => {
      const params = new URLSearchParams({ snapshot_id: id, depth: "1" });
      if (run !== null) params.set("run_id", String(run));
      return apiFetch(`${V1}/stories/${kind}/${encodeURIComponent(entity)}?${params}`, Story, { signal });
    },
    staleTime: Infinity,
    enabled: kind !== null,
  });
}

/** The Pivot: one POST per measure, dimensions, filter and window. */
export function useAnalysis(id: string, body: AnalyzeBody) {
  return useQuery({
    queryKey: keys.analysis(id, body),
    queryFn: ({ signal }) => {
      const post: Record<string, unknown> = { snapshot_id: id, measure: body.measure, dimensions: body.dimensions };
      if (body.q) post["q"] = body.q;
      // Nanoseconds exceed a JavaScript number: sent as the decimal strings they are.
      if (body.from_ns) post["from_ns"] = body.from_ns;
      if (body.to_ns) post["to_ns"] = body.to_ns;
      return apiFetch(`${V1}/analyze`, Analysis, { post, signal });
    },
    staleTime: Infinity,
  });
}

export function useCollections() {
  return useQuery({
    queryKey: keys.collections,
    queryFn: ({ signal }) => apiFetch(`${V1}/collections`, Collections, { signal }),
  });
}

/**
 * Pin a collection (`POST /snapshots`). A prepared snapshot becomes the
 * current one at once; one still being prepared is left to the caller,
 * which follows its `prepare` job (reads would answer `NOT_PREPARED`).
 */
export function usePinSnapshot() {
  const client = useQueryClient();
  const select = useSnapshotStore((s) => s.select);
  return useMutation({
    mutationFn: (collectionId: string) =>
      apiFetch(`${V1}/snapshots`, Snapshot, { post: { collection_id: collectionId } }),
    onSuccess: (snapshot: SnapshotT) => {
      client.setQueryData(keys.snapshot(snapshot.snapshot_id), snapshot);
      // The reply carries the prepare job: its first frame is real, not a guess.
      if (snapshot.prepare) client.setQueryData(keys.job(snapshot.prepare.job_id), snapshot.prepare);
      if (snapshot.generation !== null) select(snapshot.collection_id, snapshot.snapshot_id);
    },
  });
}

/** How often an active job is polled (design §7.3: only while one runs). */
export const JOB_POLL_MS = 1000;

/** A job, polled while it is queued or running; none is asked for without an id. */
export function useJob(id: string | null) {
  return useQuery({
    queryKey: keys.job(id ?? ""),
    queryFn: ({ signal }) => apiFetch(`${V1}/jobs/${encodeURIComponent(id ?? "")}`, Job, { signal }),
    enabled: id !== null,
    refetchInterval: (query) => {
      const state = query.state.data?.state;
      return state === "queued" || state === "running" ? JOB_POLL_MS : false;
    },
  });
}

/**
 * Integrity & Coverage of a snapshot, from one read-model generation: a view
 * that names its generation stays on it however often it refetches (a
 * newer one is `current_generation`, offered, never switched to).
 */
export function useCoverage(id: string, generation: number | null) {
  return useQuery({
    queryKey: keys.coverage(id, generation),
    queryFn: ({ signal }) => {
      const q = generation === null ? "" : `?generation=${generation}`;
      return apiFetch(`${V1}/snapshots/${encodeURIComponent(id)}/coverage${q}`, Coverage, { signal });
    },
    // Naming the generation in the URL, or moving to a newer one, keeps the
    // page (and any job it follows) mounted while the answer loads; another
    // snapshot's answer is never shown under this one.
    placeholderData: <T,>(previous: T | undefined, query: { queryKey: readonly unknown[] } | undefined) =>
      query?.queryKey[2] === id ? previous : undefined,
  });
}

/** Queue a job (`verify`, a forced `prepare`). */
export function useSubmitJob() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: { kind: JobT["kind"]; snapshot_id: string; options?: Record<string, unknown> }) =>
      apiFetch(`${V1}/jobs`, Job, { post: body }),
    onSuccess: (job) => {
      client.setQueryData(keys.job(job.job_id), job);
      if (job.kind === "scan") void client.invalidateQueries({ queryKey: ["audit", "behaviour"] });
    },
  });
}

/** Queue a snapshot's `prepare` again (after it failed). */
export function useRetryPrepare() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (snapshotId: string) =>
      apiFetch(`${V1}/jobs`, Job, { post: { kind: "prepare", snapshot_id: snapshotId } }),
    onSuccess: (job) => client.setQueryData(keys.job(job.job_id), job),
  });
}

export function useSnapshot(id: string) {
  return useQuery({
    queryKey: keys.snapshot(id),
    queryFn: ({ signal }) =>
      apiFetch(`${V1}/snapshots/${encodeURIComponent(id)}`, Snapshot, { signal }),
    staleTime: Infinity,
  });
}

/** The most `ESEQ_GAP` findings one page holds (the API's maximum). */
export const GAP_PAGE = 1000;

/**
 * Recorder gaps: the replay's own `ESEQ_GAP` findings (records lost from
 * the engine's stream), counted from one page. `lowerBound` is true when
 * more follow.
 */
export function useGapCount(id: string) {
  return useQuery({
    queryKey: keys.gaps(id),
    queryFn: async ({ signal }) => {
      const query = new URLSearchParams({ snapshot_id: id, code: "ESEQ_GAP", limit: String(GAP_PAGE) });
      const page = await apiFetch(`${V1}/findings?${query}`, FindingPage, { signal });
      return { count: page.count, lowerBound: page.has_more };
    },
    staleTime: Infinity,
  });
}

/** Heatmap bins asked for: about one per 3 px of a wide canvas. */
export const HEATMAP_BINS = 300;

function windowQuery(id: string, from: string | null, to: string | null, extra: Record<string, string> = {}) {
  const q = new URLSearchParams({ snapshot_id: id, ...extra });
  if (from) q.set("from", from);
  if (to) q.set("to", to);
  return q;
}

/**
 * A new interval keeps the previous picture of the *same* symbol (and the
 * list's keyboard position) until it arrives; another symbol never shows
 * under this one's name.
 */
function sameSymbol(symbol: string) {
  return <T,>(previous: T | undefined, query: { queryKey: readonly unknown[] } | undefined): T | undefined =>
    query?.queryKey[3] === symbol ? previous : undefined;
}

export function useHeatmap(id: string, symbol: string, from: string | null, to: string | null) {
  return useQuery({
    queryKey: keys.heatmap(id, symbol, from, to),
    queryFn: ({ signal }) =>
      apiFetch(
        `${V1}/market/${encodeURIComponent(symbol)}/heatmap?${windowQuery(id, from, to, { bins: String(HEATMAP_BINS) })}`,
        Heatmap,
        { signal },
      ),
    staleTime: Infinity,
    placeholderData: sameSymbol(symbol),
  });
}

/** A symbol's lifelines in a window, of the orders filter `q` passes. */
export function useLifelines(id: string, symbol: string, from: string | null, to: string | null, q: string | null) {
  return useQuery({
    queryKey: keys.lifelines(id, symbol, from, to, q),
    queryFn: ({ signal }) =>
      apiFetch(
        `${V1}/market/${encodeURIComponent(symbol)}/lifelines?${windowQuery(id, from, to, q ? { q } : {})}`,
        Lifelines,
        { signal },
      ),
    staleTime: Infinity,
    placeholderData: sameSymbol(symbol),
  });
}

/** Pages of trades read at most (1,000 each); past that the layer says so. */
export const TRADE_PAGES = 5;

/**
 * The symbol's trades (`/events?topic=trade.executed`), for the trades
 * layer and the flow strip. The snapshot's, not the window's: the route has
 * no time filter, so the canvas clips them.
 */
export function useTrades(id: string, symbol: string) {
  return useQuery({
    queryKey: keys.trades(id, symbol),
    queryFn: async ({ signal }) => {
      const trades: Trade[] = [];
      let after: string | null = null;
      for (let page = 0; page < TRADE_PAGES; page++) {
        const q = new URLSearchParams({ snapshot_id: id, topic: "trade.executed", symbol, limit: "1000" });
        if (after) q.set("after", after);
        const body = await apiFetch(`${V1}/events?${q}`, EventPage, { signal });
        for (const e of body.events) {
          const t = toTrade(e);
          if (t) trades.push(t);
        }
        after = body.next_cursor;
        if (!body.has_more) return { trades, truncated: false };
      }
      return { trades, truncated: true };
    },
    staleTime: Infinity,
  });
}

export function useOrderStory(id: string, order: string, run: number | null) {
  return useQuery({
    queryKey: keys.story(id, order, run),
    queryFn: ({ signal }) => {
      const q = new URLSearchParams({ snapshot_id: id });
      if (run !== null) q.set("run_id", String(run));
      return apiFetch(`${V1}/stories/order/${encodeURIComponent(order)}?${q}`, Story, { signal });
    },
    staleTime: Infinity,
  });
}

/** The order's raw records (one bounded page). */
export function useOrderEvents(id: string, order: string, enabled: boolean) {
  return useQuery({
    queryKey: keys.orderEvents(id, order),
    queryFn: ({ signal }) =>
      apiFetch(`${V1}/events?${new URLSearchParams({ snapshot_id: id, order_id: order, limit: "1000" })}`, EventPage, {
        signal,
      }),
    staleTime: Infinity,
    enabled,
  });
}

// ── Overview, Participants and Market Analyse (AG18) ──────────────────────

function read<S extends z.ZodType>(key: readonly unknown[], path: string, schema: S, enabled = true) {
  return useQuery({
    queryKey: key,
    queryFn: ({ signal }) => apiFetch(path, schema, { signal }),
    staleTime: Infinity,
    enabled,
  });
}

function query(params: Record<string, string | null | undefined>): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== null && v !== undefined) q.set(k, v);
  return q.toString();
}

export function useSummary(id: string) {
  return read(["audit", "summary", id], `${V1}/summary?${query({ snapshot_id: id })}`, Summary);
}

export function useSymbols(id: string) {
  return read(["audit", "symbols", id], `${V1}/symbols?${query({ snapshot_id: id })}`, Symbols);
}

export function useParticipants(id: string) {
  return read(["audit", "participants", id], `${V1}/participants?${query({ snapshot_id: id })}`, Participants);
}

export function useParticipant(id: string, gateway: string) {
  return read(
    ["audit", "participant", id, gateway],
    `${V1}/participants/${encodeURIComponent(gateway)}?${query({ snapshot_id: id })}`,
    ParticipantDetail,
  );
}

/** Bins of the Overview's strip: about one per 8 px of a wide page. */
export const ACTIVITY_BINS = 120;

export function useActivity(id: string, symbol: string | null) {
  return read(
    ["audit", "activity", id, symbol],
    `${V1}/activity?${query({ snapshot_id: id, symbol, bins: String(ACTIVITY_BINS) })}`,
    Activity,
  );
}

export function useQuality(id: string, symbol: string, from: string | null, to: string | null) {
  return read(
    ["audit", "quality", id, symbol, from, to],
    `${V1}/market/${encodeURIComponent(symbol)}/quality?${query({ snapshot_id: id, from, to })}`,
    Quality,
  );
}

export function useFlows(id: string, symbol: string | null, from: string | null = null, to: string | null = null) {
  return read(["audit", "flows", id, symbol, from, to], `${V1}/flows?${query({ snapshot_id: id, symbol, from, to })}`, Flows);
}

/** An illustration's frames: of one symbol, or (`swimlane`) of one order; `extra` adds a window, gateway or job. */
export function useFrames(
  id: string,
  kind: string,
  symbol: string | null,
  extra: { from?: string | null; to?: string | null; gateway?: string | null; order?: string | null; job?: string | null } = {},  // prettier-ignore
) {
  return read(
    ["audit", "frames", id, kind, symbol, extra.from ?? null, extra.to ?? null, extra.gateway ?? null, extra.order ?? null, extra.job ?? null],  // prettier-ignore
    `${V1}/frames?${query({ snapshot_id: id, kind, symbol, ...extra })}`,
    Frames,
    symbol !== null || !!extra.order,
  );
}

/** A symbol's flow-ring frames: each gateway's net traded after every trade. */
export function useNetFrames(id: string, symbol: string | null) {
  return useFrames(id, "flow_ring", symbol);
}

/** A succeeded job's result; none is asked for before it succeeded. */
export function useResult(jobId: string | null) {
  return read(["audit", "result", jobId], `${V1}/results/${encodeURIComponent(jobId ?? "")}`, Result, jobId !== null);
}

// ── Market Replay (AG21) ──────────────────────────────────────────────────

/** The recorded book at the cursor; the same symbol's last book stays while the next loads. */
export function useBook(id: string, symbol: string, at: string | null) {
  return useQuery({
    queryKey: ["audit", "book", id, symbol, at] as const,
    queryFn: ({ signal }) =>
      apiFetch(`${V1}/market/${encodeURIComponent(symbol)}/book?${query({ snapshot_id: id, at })}`, BookAt, { signal }),  // prettier-ignore
    staleTime: Infinity,
    enabled: at !== null,
    placeholderData: sameSymbol(symbol),
  });
}

/** Records per page of the Replay timeline. */
export const TIMELINE_PAGE = 1000;

/** The symbol's records in the window, in canonical order (one bounded page). */
export function useWindowEvents(id: string, symbol: string, from: string | null, to: string | null) {
  const q = [from ? `time>=${from}` : "", to ? `time<${to}` : ""].filter(Boolean).join(" ");
  return read(
    ["audit", "window-events", id, symbol, from, to],
    `${V1}/events?${query({ snapshot_id: id, symbol, q: q || null, limit: String(TIMELINE_PAGE) })}`,
    EventPage,
  );
}

/** The first record naming an order (seek by id). */
export async function firstRecordOf(id: string, order: string) {
  const page = await apiFetch(`${V1}/events?${query({ snapshot_id: id, order_id: order, limit: "1" })}`, EventPage);
  return page.events[0] ?? null;
}

/** Ask a running job to stop (derivative work only). */
export function useCancelJob() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (jobId: string) => apiFetch(`${V1}/jobs/${encodeURIComponent(jobId)}/cancel`, Job, { post: {} }),
    onSuccess: (job) => client.setQueryData(keys.job(job.job_id), job),
  });
}

// ── Review state (AG31) ─────────────────────────────────────────────────────

/** One subject's disposition and its history. */
export function useDisposition(snapshotId: string, kind: "finding" | "candidate", ref: string | null) {
  return useQuery({
    queryKey: ["audit", "disposition", snapshotId, kind, ref] as const,
    enabled: ref !== null,
    queryFn: ({ signal }) =>
      apiFetch(`${V1}/dispositions?${query({ snapshot_id: snapshotId, kind, ref })}`, DispositionHistory, { signal }),
  });
}

export function useSetDisposition() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: { snapshot_id: string; subject: { kind: "finding" | "candidate"; ref: string }; state: string; reason: string }) =>
      apiFetch(`${V1}/dispositions`, Disposition, { post: body }),
    onSuccess: async () => {
      for (const key of ["disposition", "case", "behaviour"]) await client.invalidateQueries({ queryKey: ["audit", key] });
    },
  });
}

export function useCases() {
  return useQuery({ queryKey: ["audit", "cases"] as const, queryFn: ({ signal }) => apiFetch(`${V1}/cases`, Cases, { signal }) });
}

export function useCase(caseId: string | null) {
  return useQuery({
    queryKey: ["audit", "case", caseId] as const,
    enabled: caseId !== null,
    queryFn: ({ signal }) => apiFetch(`${V1}/cases/${encodeURIComponent(caseId ?? "")}`, Case, { signal }),
  });
}

export function useReviewLog(caseId: string | null) {
  return useQuery({
    queryKey: ["audit", "review-log", caseId] as const,
    queryFn: ({ signal }) => apiFetch(`${V1}/review-log?${query({ case_id: caseId, limit: "100" })}`, ReviewLog, { signal }),
  });
}

/** Every review write: refresh cases, the open case and the change log. */
function useReviewWrite<A, R>(fn: (args: A) => Promise<R>) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: async () => {
      for (const key of ["cases", "case", "review-log", "disposition"]) await client.invalidateQueries({ queryKey: ["audit", key] });
    },
  });
}

export const useCreateCase = () =>
  useReviewWrite((body: { title: string; question: string }) => apiFetch(`${V1}/cases`, Case, { post: body }));
export const useUpdateCase = () =>
  useReviewWrite((a: { caseId: string; changes: { title?: string; question?: string; status?: "open" | "closed" } }) =>
    apiFetch(`${V1}/cases/${encodeURIComponent(a.caseId)}`, Case, { method: "PATCH", body: a.changes }),
  );
export const useAddCaseItem = () =>
  useReviewWrite((a: { caseId: string; item: { snapshot_id: string; kind: string; ref: string } }) =>
    apiFetch(`${V1}/cases/${encodeURIComponent(a.caseId)}/items`, CaseItem, { post: a.item }),
  );
export const useRemoveCaseItem = () =>
  useReviewWrite((a: { caseId: string; itemId: string }) =>
    apiFetch(`${V1}/cases/${encodeURIComponent(a.caseId)}/items/${encodeURIComponent(a.itemId)}`, Case, { method: "DELETE" }),
  );
export const useAddCaseNote = () =>
  useReviewWrite((a: { caseId: string; body: string }) =>
    apiFetch(`${V1}/cases/${encodeURIComponent(a.caseId)}/notes`, CaseNote, { post: { body: a.body } }),
  );

// ── The behavioural lane (AG32) ─────────────────────────────────────────────

/** The latest scan and its detectors' candidates (of one symbol, when given); polled while a scan runs. */
export function useBehaviour(snapshotId: string, symbol: string | null = null) {
  return useQuery({
    queryKey: ["audit", "behaviour", snapshotId, symbol] as const,
    queryFn: ({ signal }) => apiFetch(`${V1}/behaviour?${query({ snapshot_id: snapshotId, symbol })}`, Behaviour, { signal }),  // prettier-ignore
    refetchInterval: (q) => {
      const state = q.state.data?.scan?.state;
      return state === "queued" || state === "running" ? JOB_POLL_MS : false;
    },
  });
}

