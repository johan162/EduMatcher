/**
 * Deep links (design §9.8): the current view's address (workspace, scope,
 * cursor, open drawer: already in its query string) plus the snapshot and
 * the basket. Never a credential: the key stays in memory, and a link opened
 * in a new session asks for it first. A link is a bookmark, not a copy of
 * the evidence.
 */
import { z } from "zod";
import { BasketItemSchema, type BasketItem } from "@/store/useBasketStore";

/** Query parameters a deep link adds, and the app removes once applied. */
export const SNAPSHOT_PARAM = "snapshot";
export const BASKET_PARAM = "basket";

function toBase64Url(text: string): string {
  const bytes = new TextEncoder().encode(text);
  let binary = "";
  for (const b of bytes) binary += String.fromCharCode(b);
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function fromBase64Url(text: string): string {
  const binary = atob(text.replace(/-/g, "+").replace(/_/g, "/"));
  return new TextDecoder().decode(Uint8Array.from(binary, (c) => c.charCodeAt(0)));
}

export function encodeBasket(items: BasketItem[]): string {
  return toBase64Url(JSON.stringify(items));
}

/** The items a link carries; none when it carries something else. */
export function decodeBasket(text: string): BasketItem[] {
  try {
    const parsed = z.array(BasketItemSchema).safeParse(JSON.parse(fromBase64Url(text)));
    return parsed.success ? parsed.data : [];
  } catch {
    return [];
  }
}

/** The link to *pathAndQuery* in *snapshotId*, with *items*. */
export function deepLink(origin: string, pathAndQuery: string, snapshotId: string | null, items: BasketItem[]): string {
  const url = new URL(pathAndQuery, origin);
  url.searchParams.delete(SNAPSHOT_PARAM);
  url.searchParams.delete(BASKET_PARAM);
  if (snapshotId) url.searchParams.set(SNAPSHOT_PARAM, snapshotId);
  if (items.length) url.searchParams.set(BASKET_PARAM, encodeBasket(items));
  return url.toString();
}
