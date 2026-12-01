import {
  DISCONNECT_BEHAVIOURS,
  PARTICIPANT_ROLES,
  SMP_ACTIONS,
  createGateway,
  defaultDisconnectBehaviour,
  writtenLastPrices,
  type DisconnectBehaviour,
  type ParticipantRole,
  type SmpAction,
  DEFAULT_SESSION_TIMEZONE,
} from "@edumatcher/schema";
import { useState } from "react";
import { useDraftStore } from "@/store/draftStore";
import { usePersona } from "@/lib/usePersona";
import { uppercaseId } from "@/lib/format";
import { removeSymbol } from "@/lib/symbols";
import {
  PARTICIPANT_FILE_COLUMNS,
  addImportedParticipants,
  readParticipantFile,
  writeParticipantFile,
} from "@/lib/participantFile";
import { Panel, Section } from "@/components/layout/Panel";
import { FieldRow } from "@/components/fields/FieldRow";
import { TextInput } from "@/components/fields/inputs";
import { CountryCombobox } from "@/components/fields/CountryCombobox";
import { Select } from "@/components/ui/Select";
import { SymbolEditorDialog } from "@/components/symbols/SymbolEditorDialog";
import { SymbolFileActions } from "@/components/symbols/SymbolFileActions";
import { GatewayAdvancedDialog } from "@/components/gateways/GatewayAdvancedDialog";
import { ColumnHead } from "@/components/ui/ColumnHead";
import { TableFileActions } from "@/components/ui/TableFileActions";

/** Select value for "key omitted": the gateway inherits the gateway default. */
const INHERIT = "__inherit__";

export function BasicsTab() {
  const draft = useDraftStore((s) => s.draft);
  const update = useDraftStore((s) => s.update);
  const { canSee } = usePersona();

  const [dialogOpen, setDialogOpen] = useState(false);
  const [editingSymbol, setEditingSymbol] = useState<string | undefined>(
    undefined,
  );
  const [advancedGatewayId, setAdvancedGatewayId] = useState<string | null>(
    null,
  );

  const openCreate = () => {
    setEditingSymbol(undefined);
    setDialogOpen(true);
  };
  const openEdit = (symbol: string) => {
    setEditingSymbol(symbol);
    setDialogOpen(true);
  };

  const onRemoveSymbol = (symbol: string) =>
    update((d) => removeSymbol(d, symbol));

  return (
    <Panel
      tabId="basics"
      title="Basics"
      intro="Define the instruments that trade on your exchange and the gateway sessions that connect to it. At least one symbol and one gateway are required."
    >
      <Section
        title="Locale"
        description="The exchange's country and time zone, written to the `locale` block. The country sets pm-scheduler's holiday calendar; the time zone decides where every process draws the line between trading days."
      >
        <FieldRow
          label="Country"
          path="country"
          htmlFor="country"
          help={{
            text: "Country pm-scheduler uses for its bank-holiday calendar and local wall-clock. Weekday, weekend and holiday schedules are each configured independently on the Sessions & Schedule tab and default to CLOSED if not set. Type a country name or ISO code -- suggestions appear after 3 characters.",
            cliFlag: "--country",
            docHref: "../docs/books/operator-market/part-1-open-the-market/030-sessions-and-scheduling.md",
          }}
        >
          <CountryCombobox
            id="country"
            aria-label="Country"
            value={draft.country}
            onChange={(v) => update((d) => (d.country = v))}
            placeholder="e.g. Sweden or SE"
          />
        </FieldRow>
        {canSee("I") && (
          <FieldRow
            label="Session time zone"
            path="sessionTimezone"
            help={{
              text: "IANA time zone (e.g. Europe/Stockholm, America/New_York) the schedule's wall-clock times are in, and that every process uses to bucket events into a trading day -- daily statistics, clearing and the session calendar. Written as locale.session_timezone only when it differs from Europe/Stockholm.",
              cliFlag: "--session-timezone",
            }}
            defaultHint={`Default: ${DEFAULT_SESSION_TIMEZONE}`}
            isSet={draft.sessionTimezone !== DEFAULT_SESSION_TIMEZONE}
            onReset={() => update((d) => (d.sessionTimezone = DEFAULT_SESSION_TIMEZONE))}
          >
            <TextInput
              aria-label="Session time zone"
              value={draft.sessionTimezone}
              onChange={(v) => update((d) => (d.sessionTimezone = v))}
              className="w-64"
            />
          </FieldRow>
        )}
      </Section>

      <Section
        title="Symbols"
        description="Each symbol is a structured instrument with required reference prices. Use Add symbol to create one; edit any row to adjust prices and (for higher personas) precision, shares, and market-maker quotes."
      >
        <FieldRow
          label="Symbols"
          path="symbols"
          required
          help={{
            text: "The instrument universe. Every symbol needs a last buy and last sell reference price. Add at least one.",
            cliFlag: "--symbols",
          }}
        >
          <div className="w-full">
            <div className="overflow-hidden rounded-md border border-border">
              <table className="w-full text-sm">
                <thead className="bg-muted text-left text-xs uppercase text-fg-subtle">
                  <tr>
                    <th className="px-3 py-2"><ColumnHead label="Symbol" help="The instrument ticker." /></th>
                    <th className="px-3 py-2"><ColumnHead label="Last buy" help="Startup seed for the last-trade reference, used until live or persisted history exists." /></th>
                    <th className="px-3 py-2"><ColumnHead label="Last sell" help="Startup seed for the last-trade reference on the sell side, used until live or persisted history exists." /></th>
                    {canSee("I") && <th className="px-3 py-2"><ColumnHead label="MM quotes" help="How many market-maker quote levels are defined for the symbol." /></th>}
                    <th className="px-3 py-2"><ColumnHead label="Status" help="Whether the symbol has both startup prices. A symbol without them is flagged: it has no reference price until it trades." /></th>
                    <th className="px-3 py-2" />
                  </tr>
                </thead>
                <tbody>
                  {draft.symbolOrder.map((symbol) => {
                    const cfg = draft.symbols[symbol]!;
                    // The prices as written, mid-range seeding included.
                    const written = writtenLastPrices(draft, cfg);
                    const missing =
                      written.lastBuyPrice === undefined ||
                      written.lastBuyPrice === null ||
                      written.lastSellPrice === undefined ||
                      written.lastSellPrice === null;
                    return (
                      <tr key={symbol} className="border-t border-border">
                        <td className="px-3 py-1.5 font-medium">{symbol}</td>
                        <td className="px-3 py-1.5">
                          {written.lastBuyPrice ?? "—"}
                        </td>
                        <td className="px-3 py-1.5">
                          {written.lastSellPrice ?? "—"}
                        </td>
                        {canSee("I") && (
                          <td className="px-3 py-1.5">
                            {cfg.marketMakerQuotes?.length ?? 0}
                          </td>
                        )}
                        <td className="px-3 py-1.5">
                          {missing ? (
                            <span className="text-warning">
                              ⚠ prices missing
                            </span>
                          ) : (
                            <span className="text-success">✓ complete</span>
                          )}
                        </td>
                        <td className="px-3 py-1.5 text-right">
                          <button
                            type="button"
                            aria-label={`Edit ${symbol}`}
                            onClick={() => openEdit(symbol)}
                            className="mr-2 text-fg-subtle hover:text-fg"
                          >
                            ✎
                          </button>
                          <button
                            type="button"
                            aria-label={`Remove ${symbol}`}
                            onClick={() => onRemoveSymbol(symbol)}
                            className="text-fg-subtle hover:text-error"
                          >
                            ×
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                  {draft.symbolOrder.length === 0 && (
                    <tr>
                      <td
                        colSpan={canSee("I") ? 6 : 5}
                        className="px-3 py-3 text-center text-fg-subtle"
                      >
                        No symbols yet.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
            <div className="mt-2 flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={openCreate}
                className="rounded-md border border-border px-3 py-1.5 text-sm hover:bg-muted"
              >
                + Add symbol
              </button>
              <SymbolFileActions />
            </div>
          </div>
        </FieldRow>
      </Section>

      <Section
        title="Participants"
        description="Participant sessions permitted to connect. IDs are unique and uppercased. A MARKET_MAKER gateway enables quote seeding; an ADMIN gateway enables exchange-wide controls."
      >
        {canSee("I") && (
          <FieldRow
            label="Participant defaults"
            path="gatewayDefault"
            help={{
              text: "Values every gateway inherits unless its own row sets one. Leave a default as (not set) to omit it from the file. A gateway's own SMP of NONE still overrides a non-NONE default.",
              cliFlag:
                "--participant-default-smp / --participant-default-disconnect",
              docHref: "../docs/books/operator-setup/part-2-configure/010-the-configuration-workflow.md",
            }}
          >
            <div className="flex flex-wrap gap-4">
              <label className="flex items-center gap-2 text-sm">
                SMP action
                <Select
                  aria-label="Default SMP action"
                  value={draft.gatewayDefault.smpAction ?? INHERIT}
                  onValueChange={(v) =>
                    update((d) => {
                      if (v === INHERIT) delete d.gatewayDefault.smpAction;
                      else d.gatewayDefault.smpAction = v as SmpAction;
                    })
                  }
                  options={[
                    { value: INHERIT, label: "(not set)" },
                    ...SMP_ACTIONS.map((a) => ({ value: a, label: a })),
                  ]}
                />
              </label>
              <label className="flex items-center gap-2 text-sm">
                Disconnect behaviour
                <Select
                  aria-label="Default disconnect behaviour"
                  value={draft.gatewayDefault.disconnectBehaviour ?? INHERIT}
                  onValueChange={(v) =>
                    update((d) => {
                      if (v === INHERIT) {
                        delete d.gatewayDefault.disconnectBehaviour;
                      } else {
                        d.gatewayDefault.disconnectBehaviour =
                          v as DisconnectBehaviour;
                      }
                    })
                  }
                  options={[
                    { value: INHERIT, label: "(not set)" },
                    ...DISCONNECT_BEHAVIOURS.map((b) => ({ value: b, label: b })),
                  ]}
                />
              </label>
            </div>
          </FieldRow>
        )}
        <FieldRow
          label="Participant sessions"
          path="gateways"
          required
          help={{
            text: "Each row is a login session with a role. Roles: TRADER submits orders, MARKET_MAKER supplies quotes, ADMIN issues control commands.",
            cliFlag: "--participants",
          }}
        >
          <div className="w-full">
            <div className="overflow-x-auto rounded-md border border-border">
              <table className="w-full text-sm">
                <thead className="bg-muted text-left text-xs uppercase text-fg-subtle">
                  <tr>
                    <th className="px-3 py-2"><ColumnHead label="ID *" help="The gateway identifier participants connect with. Required; it appears on every order and fill." /></th>
                    <th className="px-3 py-2"><ColumnHead label="Role" help="What the participant may do: TRADER sends orders, MARKET_MAKER also quotes, ADMIN may operate the venue." /></th>
                    {canSee("I") && <th className="px-3 py-2"><ColumnHead label="Disconnect" help="What the engine does with this participant's resting orders when it disconnects: CANCEL_ALL, CANCEL_QUOTES_ONLY or LEAVE_ALL. The default depends on the role." /></th>}
                    {canSee("I") && <th className="px-3 py-2"><ColumnHead label="SMP" help="Self-match prevention: what happens if this participant's order would trade against its own resting order. NONE allows it; CANCEL_AGGRESSOR, CANCEL_RESTING and CANCEL_BOTH cancel the incoming order, the resting one, or both." /></th>}
                    {canSee("I") && <th className="px-3 py-2"><ColumnHead label="Description" help="A free-text description of the participant, for operators." /></th>}
                    <th className="px-3 py-2" />
                  </tr>
                </thead>
                <tbody>
                  {draft.gateways.map((gateway, index) => (
                    <tr key={index} className="border-t border-border">
                      <td className="px-3 py-1.5">
                        <TextInput
                          aria-label={`Gateway ${index + 1} id`}
                          value={gateway.id}
                          onChange={(v) =>
                            update((d) => {
                              d.gateways[index]!.id = v;
                            })
                          }
                          onBlur={() =>
                            update((d) => {
                              d.gateways[index]!.id = uppercaseId(
                                d.gateways[index]!.id,
                              );
                            })
                          }
                          className="w-32"
                        />
                      </td>
                      <td className="px-3 py-1.5">
                        <Select
                          aria-label={`Gateway ${index + 1} role`}
                          value={gateway.role}
                          onValueChange={(v) =>
                            update((d) => {
                              const g = d.gateways[index]!;
                              const previousDefault =
                                defaultDisconnectBehaviour(g.role);
                              g.role = v as ParticipantRole;
                              // Keep disconnect in sync when it was still at the role default.
                              if (g.disconnectBehaviour === previousDefault) {
                                g.disconnectBehaviour =
                                  defaultDisconnectBehaviour(g.role);
                              }
                            })
                          }
                          options={PARTICIPANT_ROLES.map((r) => ({
                            value: r,
                            label: r,
                          }))}
                        />
                      </td>
                      {canSee("I") && (
                        <td className="px-3 py-1.5">
                          <Select
                            aria-label={`Gateway ${index + 1} disconnect behaviour`}
                            value={gateway.disconnectBehaviour ?? INHERIT}
                            onValueChange={(v) =>
                              update((d) => {
                                const g = d.gateways[index]!;
                                if (v === INHERIT) delete g.disconnectBehaviour;
                                else g.disconnectBehaviour = v as DisconnectBehaviour;
                              })
                            }
                            options={[
                              {
                                value: INHERIT,
                                label: `(default: ${draft.gatewayDefault.disconnectBehaviour ?? "CANCEL_QUOTES_ONLY"})`,
                              },
                              ...DISCONNECT_BEHAVIOURS.map((b) => ({
                                value: b,
                                label: b,
                              })),
                            ]}
                          />
                        </td>
                      )}
                      {canSee("I") && (
                        <td className="px-3 py-1.5">
                          <Select
                            aria-label={`Gateway ${index + 1} SMP action`}
                            value={gateway.smpAction ?? INHERIT}
                            onValueChange={(v) =>
                              update((d) => {
                                const g = d.gateways[index]!;
                                if (v === INHERIT) delete g.smpAction;
                                else g.smpAction = v as SmpAction;
                              })
                            }
                            options={[
                              {
                                value: INHERIT,
                                label: `(default: ${draft.gatewayDefault.smpAction ?? "NONE"})`,
                              },
                              ...SMP_ACTIONS.map((a) => ({
                                value: a,
                                label: a,
                              })),
                            ]}
                          />
                        </td>
                      )}
                      {canSee("I") && (
                        <td className="px-3 py-1.5">
                          <TextInput
                            aria-label={`Gateway ${index + 1} description`}
                            value={gateway.description ?? ""}
                            onChange={(v) =>
                              update((d) => {
                                d.gateways[index]!.description = v || undefined;
                              })
                            }
                            className="w-full"
                          />
                        </td>
                      )}
                      <td className="px-3 py-1.5 text-right">
                        {canSee("E") && gateway.role === "MARKET_MAKER" && (
                          <button
                            type="button"
                            aria-label={`Advanced settings for ${gateway.id || index + 1}`}
                            title="Advanced market-maker settings"
                            onClick={() => setAdvancedGatewayId(gateway.id)}
                            className="mr-2 text-fg-subtle hover:text-fg"
                          >
                            ⚙
                          </button>
                        )}
                        <button
                          type="button"
                          aria-label={`Remove gateway ${gateway.id || index + 1}`}
                          onClick={() =>
                            update((d) => {
                              d.gateways.splice(index, 1);
                            })
                          }
                          className="text-fg-subtle hover:text-error"
                        >
                          ×
                        </button>
                      </td>
                    </tr>
                  ))}
                  {draft.gateways.length === 0 && (
                    <tr>
                      <td
                        colSpan={canSee("I") ? 6 : 3}
                        className="px-3 py-3 text-center text-fg-subtle"
                      >
                        No gateways yet.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
            <div className="mt-2 flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() =>
                  update((d) => {
                    const id = `GW${String(d.gateways.length + 1).padStart(2, "0")}`;
                    d.gateways.push(createGateway(id));
                  })
                }
                className="rounded-md border border-border px-3 py-1.5 text-sm hover:bg-muted"
              >
                + Add participant
              </button>
              <TableFileActions
                noun="participants"
                columns={PARTICIPANT_FILE_COLUMNS}
                empty={draft.gateways.length === 0}
                read={readParticipantFile}
                add={addImportedParticipants}
                write={writeParticipantFile}
              />
            </div>
          </div>
        </FieldRow>
      </Section>

      <SymbolEditorDialog
        open={dialogOpen}
        onOpenChange={setDialogOpen}
        mode={editingSymbol ? "edit" : "create"}
        symbolName={editingSymbol}
      />

      {advancedGatewayId && (
        <GatewayAdvancedDialog
          open={advancedGatewayId !== null}
          onOpenChange={(o) => !o && setAdvancedGatewayId(null)}
          gatewayId={advancedGatewayId}
        />
      )}
    </Panel>
  );
}
