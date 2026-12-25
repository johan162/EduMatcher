import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { apiFetch } from "@/api/apiFetch";
import { ApiError, NetworkError } from "@/api/errors";
import { Status } from "@/api/schemas";
import { landingPath } from "@/router/RoleGuard";
import { useAuthStore, type Role } from "@/store/useAuthStore";
import { LoginCard } from "@/shell/LoginCard.js";
import appVersion from "../version.json";

const ROLES: readonly string[] = ["TRADER", "MARKET_MAKER", "ADMIN"];

/**
 * Login with an API key, probed with `GET /api/v1/status`, which answers the
 * gateway id and its engine role in one call. The key is passed to the probe
 * explicitly and stored only once it has proved valid, and only in memory
 * (useAuthStore), so a reload asks for it again.
 */
export function LoginPage() {
  const navigate = useNavigate();
  const login = useAuthStore((s) => s.login);
  const role = useAuthStore((s) => s.role);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Already logged in (back navigation): go to the role's landing page.
  useEffect(() => {
    if (role) navigate(landingPath(role), { replace: true });
  }, [role, navigate]);

  async function onSubmit(candidate: string) {
    setBusy(true);
    setError(null);
    try {
      const status = await apiFetch("/api/v1/status", Status, { apiKey: candidate });
      if (!ROLES.includes(status.gateway_role)) {
        throw new ApiError(403, "ROLE_UNSUPPORTED", `Unsupported role: ${status.gateway_role}`);
      }
      const gotRole = status.gateway_role as Role;
      login(candidate, status.gateway_id, gotRole);
      navigate(landingPath(gotRole), { replace: true });
    } catch (err) {
      setError(describeLoginError(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <LoginCard
      app="pm-clearing-ui"
      version={appVersion.version}
      tagline="Read-only positions, P&L and settlement"
      hint="Use the key of your trading gateway (or an ADMIN gateway). Read-only keys have no clearing data. The key is kept in memory for this tab only."
      busy={busy}
      error={error}
      onSubmit={(key) => void onSubmit(key)}
    />
  );
}

/** Only a 401 means the key is unknown; a 403 is a known key that is refused. */
export function describeLoginError(err: unknown): string {
  if (err instanceof NetworkError) return "Cannot reach the API gateway. Is pm-api-gwy running?";
  if (err instanceof ApiError) {
    if (err.status === 401) return "Invalid API key.";
    if (err.code === "READ_ONLY") return "This is a read-only key: it has no clearing data.";
    if (err.status === 503) return "Gateway reached, but the engine did not answer. Is pm-engine running?";
    return `${err.code}: ${err.message}`;
  }
  return err instanceof Error ? err.message : "Login failed.";
}
