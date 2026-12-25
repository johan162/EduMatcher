import { useCallback, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useSession } from "@/api/queries";
import { HelpDrawer } from "@/components/help/HelpDrawer";
import { ExplainToggle } from "@/components/shared/Explain";
import { AppBar } from "@/shell/AppBar.js";
import { HelpToggle, useHelpShortcut } from "@/shell/HelpButton.js";
import { SessionIndicator } from "@/shell/SessionIndicator.js";
import { useAuthStore } from "@/store/useAuthStore";
import { CONNECTION_BADGE, useConnectionStore } from "@/store/useConnectionStore";
import appVersion from "../../version.json";

export function TopBar() {
  const navigate = useNavigate();
  const gatewayId = useAuthStore((s) => s.gatewayId);
  const role = useAuthStore((s) => s.role);
  const logout = useAuthStore((s) => s.logout);
  const connection = useConnectionStore((s) => s.state);
  // A phase from a gateway that no longer answers is stale: shown as Unknown.
  const session = useSession();
  const phase = session.isError ? undefined : session.data;
  const [helpOpen, setHelpOpen] = useState(false);
  const closeHelp = useCallback(() => setHelpOpen(false), []);
  const toggleHelp = useCallback(() => setHelpOpen((v) => !v), []);
  useHelpShortcut(toggleHelp);

  return (
    <>
      <AppBar
        app="pm-clearing-ui"
        version={appVersion.version}
        context={<span className="ms-dim">read-only</span>}
        session={
          <SessionIndicator
            state={phase?.state ?? null}
            nextState={phase?.next?.state ?? null}
            nextAt={phase?.next?.at ?? null}
            timeZone={session.data?.session_timezone ?? "UTC"}
          />
        }
        tools={<ExplainToggle />}
        help={<HelpToggle open={helpOpen} onClick={toggleHelp} />}
        connection={{ state: CONNECTION_BADGE[connection], detail: "pm-api-gwy" }}
        identity={{
          id: gatewayId,
          role,
          onLogout: () => {
            logout();
            navigate("/login", { replace: true });
          },
        }}
      />
      {helpOpen && <HelpDrawer onClose={closeHelp} />}
    </>
  );
}
