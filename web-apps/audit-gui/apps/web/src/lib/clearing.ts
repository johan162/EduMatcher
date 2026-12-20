/**
 * The link to the clearing GUI (design §9.5): durable positions and P&L
 * live there, so a gateway's profile opens its clearing trades with the
 * gateway, symbol and the snapshot's days. The clearing GUI is a separate
 * site with its own login, on the same host at its default port.
 */

export const CLEARING_GUI_PORT = 8096;

export function clearingTradesLink(
  gateway: string,
  symbol: string | null,
  days: string[],
  where: { protocol: string; hostname: string } = window.location,
): string {
  const url = new URL(`${where.protocol}//${where.hostname}:${CLEARING_GUI_PORT}`);
  url.pathname = `/participants/${encodeURIComponent(gateway)}/trades`;
  if (symbol) url.searchParams.set("symbol", symbol);
  const sorted = [...days].sort();
  if (sorted.length) {
    url.searchParams.set("from", sorted[0]!);
    url.searchParams.set("to", sorted.at(-1)!);
  }
  return url.toString();
}
