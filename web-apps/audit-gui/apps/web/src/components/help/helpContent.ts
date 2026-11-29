/**
 * Static help content for the help drawer (clearing-gui's block structure).
 * Mark and mask wording comes from lib/marks, the same constants the canvas
 * and its lists use, so help and screen cannot drift apart.
 */
import { END_MARKS, MASK_EFFECT, MASK_LABEL } from "@/lib/marks";

export interface HelpBlock {
  heading?: string;
  paragraphs?: string[];
  bullets?: string[];
}

export interface HelpTopic {
  id: string;
  title: string;
  blocks: HelpBlock[];
  /** Book chapters that explain the topic's concepts (design §9.9). */
  reading?: string[];
}

const TG = (file: string, title: string) => `Training Guide, "${title}" (docs/books/training-guide/${file}.md)`;

export const HELP_TOPICS: HelpTopic[] = [
  {
    id: "getting-started",
    title: "Getting Started",
    blocks: [
      {
        heading: "What is this?",
        paragraphs: [
          "A read-only review of the retained audit trail: what the exchange recorded, reconstructed by pm-audit-replay's own rules. It talks only to pm-api-gwy, and only an ADMIN key may read audit evidence.",
          "Nothing here can trade, change the exchange, or edit the evidence.",
        ],
      },
      {
        heading: "First steps",
        bullets: [
          "Choose an evidence collection in the top bar. It is pinned as a snapshot: every file's size and hash, and the active audit.log's complete lines. Every view reads that snapshot, so pages never drift onto records written later.",
          "Read the evidence banner before anything else: it says what the snapshot covers and what it cannot support.",
          "Open Market, pick a symbol, and brush the chart to zoom. Click a lifeline (or press Enter on it in the list) for the order's story.",
        ],
      },
      {
        heading: "This release",
        paragraphs: [
          "Every workspace is built: Overview, Findings, Market, Participants, Explorer, Integrity & Coverage and Investigations.",
          "Review state is the GUI's own: a disposition (unreviewed, in review, explained, needs follow-up, escalated) on a finding's evidence card, with a required reason, and review cases in Investigations. Nothing is deleted: a new disposition supersedes the old one, and a removed case item stays, marked. \"Explained\" changes no threshold and hides nothing. Every change is in the case's change log.",
        ],
      },
    ],
  },
  {
    id: "evidence",
    title: "Evidence banner",
    blocks: [
      {
        paragraphs: [
          "Above every workspace once a snapshot is pinned. It cannot be folded while a check has failed: a failed manifest, or a FAIL or ERROR in an attached pm-sim-forensics report.",
        ],
      },
      {
        heading: "What each line means",
        bullets: [
          "Extent: the first and last record on the receipt clock, the records and the engine runs.",
          "Gaps: recorder gaps are the replay's ESEQ_GAP findings, records the engine published that pm-audit never received. \"no recorder gap\" is a measured zero; an error is never shown as zero.",
          "Manifest: \"checked, unanchored\" means the hash chain and every archive match, but no copy of the head hash is kept outside this host, so a rewritten chain would not show. \"failed\" lists each problem. \"no manifest\" means no day has been archived.",
          "Forensics: the checks of a pm-sim-forensics report beside the collection, per status. SKIPPED (its data was absent) and ERROR (the check broke) are never a pass. A report about other audit files is flagged and not used.",
          "Not available: each analysis the evidence cannot support, with its reason code (hover for the detail).",
        ],
      },
    ],
  },
  {
    id: "replay",
    title: "Market Replay",
    reading: [TG("040-amending-orders", "Amending Orders"), TG("050-order-types", "Order Types Deep Dive"), TG("070-auctions", "Auctions")],
    blocks: [
      {
        paragraphs: [
          "Replay puts a cursor on the canvas: a receipt time, and the record under it. Step by event, trade, phase, episode or finding (the arrow keys too), seek by order id, trade id, record key or time, or click the canvas. A step across more than 5 s says how much idle time it skipped.",
        ],
      },
      {
        heading: "The three modes",
        bullets: [
          "Recorded: the book at the cursor is the last valid recorded observation, with its age; one that ended (a phase change, an uncross, lost records, the engine stopping) is not carried past that.",
          "Reproduced: a re-run in the worker, its verdict and first divergence placed against the cursor. A divergence is a banner, never an agreement.",
          "Queue explanation: the order under the cursor, its place in its level after every change, read from the re-run. Past the first divergence, or without a reproducible trail, the queue is not determinable and says why.",
          "The jobs answer for the whole trail: seeking anywhere, backwards too, reads that answer without re-running.",
          "Illustrate plays the window on the same cursor: the queue ladder (level bars from the recording; a block per order only after Reproduce the queue order), layering and the momentum path (one gateway's orders), the domino chain (dashed links are inferred), the price corridor (thresholds from the recorded configuration), the auction curves (the indicative price alone when no book was observed during the call) and the SMP collision. An order's swimlane is in the Explorer drawer, under Messages.",
        ],
      },
    ],
  },
  {
    id: "market",
    title: "Market canvas",
    reading: [TG("070-auctions", "Auctions"), TG("110-risk-controls", "Risk Controls")],
    blocks: [
      {
        paragraphs: [
          "One symbol on one time axis. Three bands: the session phase on top, the depth heatmap with order lifelines and trades in the middle, and the signed flow strip at the bottom.",
        ],
      },
      {
        heading: "Depth heatmap",
        bullets: [
          "Cells are recorded book observations only: the displayed quantity per price level, bids blue and asks amber, darker for more.",
          "An observation is valid until the next one, a phase change, an uncross, lost records or the engine stopping. Nothing is interpolated; a bin without a valid observation is empty.",
          "Bins are never finer than the median time between observations (the cadence line under the symbol).",
          `${MASK_LABEL.gap}, hatched red: ${MASK_EFFECT.gap}.`,
          `${MASK_LABEL.halt}, hatched amber: ${MASK_EFFECT.halt}.`,
        ],
      },
      {
        heading: "Order lifelines",
        bullets: [
          "Each order or quote leg is a bar at its price from its admission to its end, thicker for more displayed quantity, dashed while a stop is held off the book.",
          "A new segment starts at every fill, iceberg refill, amendment or trigger.",
          ...Object.values(END_MARKS).map((m) => `${m.glyph} ${m.text}`),
          "Over 5,000 segments the lifelines are summed per price level instead; brush a shorter interval to see each order.",
          "The list under the chart holds the same lifelines with their end reasons in words: arrow keys move, Home and End jump, Enter opens.",
        ],
      },
      {
        heading: "Analyse › Patterns",
        bullets: [
          "The latest scan's candidates for this symbol, one row per rule on the window's time axis, red when escalated, each with the rule's comparisons and baseline. A mark opens the candidate's card in Findings › Behaviour.",
          "There is no single \"manipulation probability\" for a symbol: each rule speaks for itself. Without a scan the tab says so.",
        ],
      },
      {
        heading: "Trades and flow",
        bullets: [
          "▲ buyer-initiated and ▼ seller-initiated trades, ◆ auction prints; the size of a mark grows with the quantity.",
          "The flow strip sums aggressive volume per bin: up for buyer-initiated, down for seller-initiated. Auction prints have no aggressor and are not signed.",
        ],
      },
      {
        heading: "Zoom and links",
        bullets: [
          "Drag across the chart (a brush) to set the interval; \"Whole session\" undoes it. Back and Forward restore earlier intervals.",
          "The interval, the symbol and an open drawer are in the address: copy it to share the exact view of this snapshot.",
        ],
      },
    ],
  },
  {
    id: "drawer",
    title: "Order drawer",
    blocks: [
      {
        bullets: [
          "Story: pm-audit-replay's narration of the order's episodes, fact by fact, in canonical order. Links between episodes carry their confidence (RECORDED, CERTAIN, STRONG, HEURISTIC).",
          "Checks: the replay's findings on those episodes, with code, severity and lane, or \"No finding on this order's episodes.\"",
          "Raw evidence: every retained record naming the order, with its topic, payload and audit file:line, the exact bytes the story was told from.",
          "A story never crosses into another engine run: the drawer asks for the lifeline's run.",
        ],
      },
    ],
  },
  {
    id: "findings",
    title: "Findings & basket",
    reading: [TG("180-exchange-observer-processes", "Exchange Observer Processes"), TG("200-drop-copy-replay-recovery", "Drop-Copy Replay & Recovery Patterns")],
    blocks: [
      {
        paragraphs: [
          "Findings are listed in four lanes: evidence (the trail is incomplete here), consistency (recorded facts break an invariant), operations (a participant, the configuration or the infrastructure did something) and behaviour (the candidates of a detector scan, never shown as empty: without a scan it says so).",
        ],
      },
      {
        heading: "The behavioural lane",
        bullets: [
          "It shows the latest scan: its state, the profile and each rule's version, and per rule its state, how many comparisons it made and its candidates. A rule that could not run says why (unsupported, insufficient data), never \"none\".",
          "A candidate has the rule's own strength and whether it is escalated (its key recurs: review first). Strength is not a severity and not a probability: severity is the replay's.",
          "Its card states the rule, what it does not establish, every threshold, the baseline it was compared with, its measurements and evidence, the counter-explanations, and its disposition.",
          "Each rule's row names its scope and what it left out (recording gaps, a partial last window); the line above names the rules tested and those that could not run. With no rule completed there is no count, never zero.",
          "Pin a candidate to the basket from its card: an evidence bundle states it as the rule's candidate and what it does not establish (intent, common ownership, misconduct), and Add the basket puts it in a case. Open in Market Replay plays it with a window of context either side.",
          "Run a scan takes a profile that names every parameter (there is no default); it starts from the profile the last scan ran. A new scan never changes an earlier one's result.",
          "The threshold workbench re-runs one rule at several values of one parameter over this and other snapshots, and shows the candidate counts beside the labels found and missed in labelled scenario sessions. Each value is a new profile version; Scan with this version runs it.",
        ],
      },
      {
        heading: "The evidence card",
        bullets: [
          "Claim: what the finding states. Does not establish: what it does not show. Read both before anything else.",
          "Counter-explanations: what to rule out first. On a snapshot with engine-wide gaps, a consistency finding names them: an absent message inside a gap is not an engine defect.",
          "Rule and measurement, the episode's events (the finding's own line marked), the raw source lines and the episode's weakest link.",
          "Open in Explorer or Market for the context around it.",
        ],
      },
      {
        heading: "The evidence basket",
        bullets: [
          "Pin to basket (or press b) on an open card, episode or order, or on a gap row. Each item keeps its snapshot and read-model generation; one from another snapshot is flagged.",
          "The basket is kept in this browser. Its deep link carries this view (filter, page, open card), the snapshot and the basket, never the key: opened elsewhere it asks for the key, then restores them.",
          "Export, in the basket: an evidence bundle of this snapshot's items (the pinned descriptor, each item with the API request that answers it again, a summary), or the snapshot's tables as CSV or Parquet for a notebook. Each archive lists every file's hash, what was redacted (credentials, the recorded configuration text, host paths) and what was cut. Parquet needs the audit extra on the gateway's host.",
        ],
      },
    ],
  },
  {
    id: "overview",
    title: "Overview",
    reading: [TG("150-statistics-reporting", "Statistics & Reporting"), TG("195-closing-the-day", "Closing the Day: Settlement (`pm-eod`)")],
    blocks: [
      {
        paragraphs: [
          "Where to look first. Every tile says its scope and how it counts: executions once per trade, admitted orders apart from quote legs, and executions and shares per symbol (never summed across symbols). Behavioural candidates appear only after a completed scan.",
        ],
      },
      {
        heading: "Reading it",
        bullets: [
          "The strip counts orders admitted, executions, owner and system cancellations and rejected entries per time bin, with the phases and gaps shaded. Brush it to open the interval in Market. Simulator news is not marked: its clock offset to the engine is not measured.",
          "Needs review lists each lane's first findings, each opening its evidence card. What changed? needs comparison analytics, which are not in this release.",
          "Debrief runs the session report (timeline, market quality, every gateway's page, notable episodes by their rules), or one gateway's own page for a student: every other gateway under an alias, no reserve data, no other gateway's records. Teaching clips are SVG frame strips, marked as not evidence. The simulator's true value is added only for a finished session with simulator context.",
          "Views, in the top bar: the starter views of the reviewer journeys, and your own, saved by name in this browser (the workspace, its filter and layout; never the snapshot or the key).",
        ],
      },
    ],
  },
  {
    id: "participants",
    title: "Participants",
    reading: [TG("090-market-making", "Market Making"), TG("120-pnl-clearing", "P&L & Clearing")],
    blocks: [
      {
        paragraphs: [
          "How did this gateway behave? The list ranks gateways by a metric you choose, each figure with its denominator. A profile's tabs show each metric's definition and sample counts; no strategy label is inferred.",
        ],
      },
      {
        heading: "Reading it",
        bullets: [
          "Counterparties: each trade once, seller to buyer, in the symbol's shares; a pair's share is of all its seller sold and of all its buyer bought.",
          "The flow ring and the Sankey play the recorded trades: play, pause, step, next trade and speed move one cursor, shared with the frame table. A gap holds the last recorded state under a hatched no-data overlay; idle periods are skipped and listed. With reduced motion, or using only the keyboard, the static final state and the table come first; Animated is one click away. Cycles light up only from a completed circular_ring scan, dashed red once their last leg has traded, with the rule's window and tolerance stated.",
          "Inventory & outcomes: the outcome funnel (submitted, rejected or admitted, then each order's end, partially filled ones counted within their end) and the path of net traded in window, which is not a position.",
          "Pin two gateways and open Compare pinned gateways: coverage differences come first, then the metrics side by side, the funnels on one scale and the inventory paths on shared axes.",
          "Open in clearing opens the gateway's clearing trades with the symbol and the snapshot's days.",
        ],
      },
    ],
  },
  {
    id: "explorer",
    title: "Explorer",
    blocks: [
      {
        paragraphs: [
          "Episodes first: the replay's own units (an order's life, a trade, a quote, a phase, a gateway's session, and orphan records it could tie to nothing), each with its narration, outcome and findings. Raw shows the records with the same scope; Pivot answers a question across them.",
        ],
      },
      {
        heading: "Reading it",
        bullets: [
          "The filter bar takes the episodes grammar: kind:order gateway:TRADER02 end:cancel.owner phase:continuous, code:TERMINAL_MISSING, confidence<=HEURISTIC. Order fields (side, type, end, lifetime, phase) apply to orders only.",
          "A window (from Market's Open in Explorer) lists the episodes overlapping it. One the window cuts says \"began before the window\" or \"continues after the window\" and keeps its recorded outcome: a cut is context, never a violation.",
          "Raw keeps the scope it can (gateway, symbol, run, the window) and names the clauses raw records do not have.",
          "A highlighted UNKNOWN_TOPIC or UNKNOWN_ENUM is something the replay could not name; it is shown, never dropped.",
          "The drawer: Story, Causality (recorded links in bold, inferred ones in italics with their confidence; Recorded links only hides the inferred), Market context, Checks and Raw evidence.",
          "Pivot: a measure (owner-cancel rate, orders, median lifetime) by up to two dimensions, over admitted orders. Every cell opens its rows in Episodes.",
        ],
      },
    ],
  },
  {
    id: "integrity",
    title: "Integrity & Coverage",
    reading: [TG("160-persistence-recovery", "Persistence & Recovery"), TG("180-exchange-observer-processes", "Exchange Observer Processes")],
    blocks: [
      {
        paragraphs: [
          "Four kinds of confidence, each in its own section, because none stands in for another: integrity (do the retained bytes agree with the manifest?), coverage (what was recorded, and where are the gaps?), link confidence (how the replay tied facts together) and behavioural strength (which scan, if any, the behavioural lane rests on).",
        ],
      },
      {
        heading: "Reading it",
        bullets: [
          "Integrity says Failed when the manifest, a retained file or the latest verify failed. Checked, unanchored means everything matches, but no copy of the head hash is kept off this host, so a rewritten chain would not show. It never says verified.",
          "Verify now re-hashes every pinned file in the worker and shows what changed or went missing.",
          "The gap map lists each break of the engine-wide sequence. Its scope names the lost topics when every lost message is accounted for; unknown means a lost message's topic never spoke again, so every conclusion that needs the whole trail is affected.",
          "Re-run and queue: each prerequisite of pm-audit-replay rerun, met, missing or unknown, and the earliest missing one. When all are met, Request re-run runs it in the worker: the fresh engine's outputs against the recording, the first divergence and both versions. Agreement is with this engine build and the recorded inputs.",
          "Read model: the generation this view reads. A rebuild publishes a new one, offered at the top; the view stays on its own until you choose.",
        ],
      },
    ],
  },
  {
    id: "investigations",
    title: "Investigations and review state",
    reading: [TG("180-exchange-observer-processes", "Exchange Observer Processes")],
    blocks: [
      {
        paragraphs: [
          "Review state is the GUI's own record of what reviewers decided. It never changes the audit files, the read models, a detector's thresholds or what a view shows.",
        ],
      },
      {
        heading: "Dispositions",
        bullets: [
          "A finding's evidence card has a Review section: unreviewed, in review, explained, needs follow-up or escalated, with who set it, when and why. A reason is required.",
          "A new disposition supersedes the current one, which stays in the history, struck through. Explained means a reviewer found an explanation: the finding is still listed.",
        ],
      },
      {
        heading: "Cases",
        bullets: [
          "Open case takes a title and the question the investigation answers; your key's gateway owns it.",
          "In the evidence basket, Add the basket adds every item to an open case with the snapshot it came from. A finding is added by its stable reference, not its position on a page.",
          "A case lists its items with each finding's disposition, the snapshots, notes and the change log. Remove marks an item removed; it stays in the record. A closed case takes nothing new until it is reopened.",
          "A case is not a legal hold: keeping its evidence needs a retention policy.",
        ],
      },
    ],
  },
  {
    id: "filters",
    title: "Filters",
    blocks: [
      {
        paragraphs: [
          "The filter bar above the lifelines takes a small typed grammar, read by the server: clauses separated by spaces, all of which must hold. A clause is a field, an operator and a value, e.g. gateway:TRADER01 end:cancel.owner lifetime<500ms phase:continuous.",
          "The server shows what it understood as chips; × removes one. A field or value it does not know is refused with its reason and what you may have meant, never ignored. The filter is in the address bar, so a copied link keeps it.",
        ],
      },
      {
        heading: "Writing a clause",
        bullets: [
          "field:value is equals. After : a comma list means any of them: gateway:TRADER01,TRADER02.",
          "< <= > >= compare a number, a duration or a time. A field may appear twice only to bound a range: lifetime>1s lifetime<5s.",
          'Durations need a unit: ns, us, ms, s, m, h (e.g. 500ms, 1.5s). Values with spaces or commas go in double quotes: type:"A B".',
          "Field names are lower case; values such as phases and sides can be written in any case.",
        ],
      },
      {
        heading: "Lifeline fields",
        bullets: [
          "gateway:TRADER01 — the order's gateway.",
          "side:buy or side:sell.",
          "type:LIMIT — the order type as recorded.",
          "end: how the order really ended, whatever the window cuts: end:filled, end:cancel.owner, end:cancel.system, end:expired, or end:open (still resting when its run's records end).",
          "lifetime<500ms — admission to end. An order that never ended has no lifetime, so no bound matches it.",
          "phase: the market phase it was admitted in: phase:pre_open, phase:opening_auction, phase:continuous, phase:closing_auction, phase:closed.",
          "run:0 — the engine run.",
        ],
      },
    ],
  },
  {
    id: "clocks",
    title: "Clocks & units",
    blocks: [
      {
        bullets: [
          "Times are on the receipt clock: when pm-audit received the record, in UTC, to the millisecond. It is the only clock on every record. Several effects of one command share one stamp.",
          "Prices are integer ticks, shown as money only with the tick_decimals the records state; a symbol without one shows ticks.",
          "Engine runs are numbered from 0 in the snapshot; an order id reused after a restart is a different order in another run.",
        ],
      },
    ],
  },
];
