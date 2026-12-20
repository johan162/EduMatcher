/** Number formats the aggregate screens share: counts, shares, durations, averages. */

export function count(n: number): string {
  return n.toLocaleString("en-US");
}

/** A share (0-1) as a percentage; "—" when it is undefined. */
export function percent(share: number | null, digits = 1): string {
  return share === null ? "—" : `${(share * 100).toFixed(digits)}%`;
}

/** Nanoseconds (a decimal string) in seconds. */
export function seconds(ns: string | null, digits = 3): string {
  return ns === null ? "—" : `${(Number(BigInt(ns)) / 1e9).toFixed(digits)} s`;
}

/** A fractional tick figure (an average) in money at the recorded scale, or in ticks without one. */
export function tickMoney(ticks: number | null, decimals: number | null): string {
  if (ticks === null) return "—";
  if (decimals === null) return `${ticks.toFixed(2)} ticks`;
  return (ticks / 10 ** decimals).toFixed(decimals + 2);
}
