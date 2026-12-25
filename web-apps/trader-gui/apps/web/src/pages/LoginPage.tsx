import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ApiError, apiFetch } from "@/api/apiFetch.js";
import { hydrateFromBootstrap } from "@/lib/bootstrap.js";
import { useAuthStore } from "@/store/useAuthStore.js";
import type { BootstrapAdmin, BootstrapTrader, StatusResponse } from "@/types/index.js";
import { env } from "@/lib/env.js";
import { LoginCard } from "@/shell/LoginCard.js";
import appVersion from "../version.json";

/**
 * Probe with the candidate key passed explicitly rather than through
 * `useAuthStore`. Storing it first would flip the app to "authenticated" with
 * a guessed role, and `useWebSocketManager` would open three sockets against
 * a key that may turn out to be invalid. `apiFetch` merges `init.headers`
 * last, so this override wins over the store-derived header.
 */
function withKey(key: string): RequestInit {
  return { headers: { Authorization: `Bearer ${key}` } };
}

/**
 * Login (§7.2).
 *
 * `GET /status` is the login probe rather than `/symbols` because it returns
 * `gateway_role` in the same call, so role-aware routing needs no second
 * round-trip. `GET /bootstrap/{role}` then hydrates the stores before the
 * WebSockets open.
 *
 * The key lives in memory only (§7.1) — never localStorage/sessionStorage. A
 * page reload therefore returns here, which is intentional for a classroom
 * system on localhost.
 */
export function LoginPage() {
  const navigate = useNavigate();
  const login = useAuthStore((s) => s.login);
  const authed = useAuthStore((s) => s.apiKey !== null);

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Already authenticated (e.g. back-navigation): go to the role landing.
  useEffect(() => {
    if (authed) navigate("/", { replace: true });
  }, [authed, navigate]);

  async function onSubmit(candidate: string) {
    setBusy(true);
    setError(null);

    try {
      const status = await apiFetch<StatusResponse>("/api/v1/status", withKey(candidate));
      const role = status.gateway_role;
      if (role !== "TRADER" && role !== "MARKET_MAKER" && role !== "ADMIN") {
        throw new ApiError(403, "ROLE_UNSUPPORTED", `Unsupported role: ${String(role)}`);
      }

      const bootstrap =
        role === "ADMIN"
          ? await apiFetch<BootstrapAdmin>("/api/v1/bootstrap/admin", withKey(candidate))
          : await apiFetch<BootstrapTrader>("/api/v1/bootstrap/trader", withKey(candidate));

      hydrateFromBootstrap(bootstrap);
      if (bootstrap.incomplete.length > 0) {
        console.warn("[login] bootstrap incomplete:", bootstrap.incomplete);
      }
      // Last: this is what opens the WebSockets and unblocks the AppShell.
      login(candidate, bootstrap.gateway_id ?? "", role, status.gateway_count);
      navigate("/", { replace: true });
    } catch (err) {
      setError(describeLoginError(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <LoginCard
      app="pm-trading-ui"
      version={appVersion.version}
      tagline={env("VITE_APP_TITLE", "Trading desk")}
      hint="The key is held in memory for this tab only and is never written to browser storage. Reloading the page requires re-entering it."
      busy={busy}
      error={error}
      onSubmit={(key) => void onSubmit(key)}
    />
  );
}

/**
 * Only a 401 means the key is unknown. A 403 is a known key refused: a
 * read-only key (`READ_ONLY`), or a gateway the engine will not authenticate
 * (`ENGINE_AUTH`, e.g. one already connected elsewhere), whose reason the
 * user needs to see.
 */
export function describeLoginError(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 401) return "Invalid API key.";
    if (err.code === "READ_ONLY") return "ROLE_UNSUPPORTED: Unsupported role: READ_ONLY";
    if (err.status === 503) {
      return "Gateway reached, but the engine did not answer. Is pm-engine running?";
    }
    return `${err.code}: ${err.message}`;
  }
  // fetch() rejects (rather than resolving non-ok) when the gateway is down.
  return "Cannot reach the API gateway. Is pm-api-gwy running?";
}
