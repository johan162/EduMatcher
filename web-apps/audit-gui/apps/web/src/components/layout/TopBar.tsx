import { useCallback, useState } from "react";
import { useNavigate } from "react-router-dom";
import { BasketToggle } from "@/components/basket/Basket";
import { HelpDrawer } from "@/components/help/HelpDrawer";
import { ExplainToggle } from "@/components/shared/Explain";
import { SnapshotPicker } from "@/components/snapshot/SnapshotPicker";
import { AppBar } from "@/shell/AppBar.js";
import { HelpToggle, useHelpShortcut } from "@/shell/HelpButton.js";
import { useAuthStore } from "@/store/useAuthStore";
import { CONNECTION_BADGE, useConnectionStore } from "@/store/useConnectionStore";
import { ViewsMenu } from "./ViewsMenu";
import appVersion from "../../version.json";

/** No session indicator: this application reviews recorded evidence, not the running market. */
export function TopBar() {
  const navigate = useNavigate();
  const gatewayId = useAuthStore((s) => s.gatewayId);
  const logout = useAuthStore((s) => s.logout);
  const connection = useConnectionStore((s) => s.state);
  const [helpOpen, setHelpOpen] = useState(false);
  const closeHelp = useCallback(() => setHelpOpen(false), []);
  const toggleHelp = useCallback(() => setHelpOpen((v) => !v), []);
  useHelpShortcut(toggleHelp);

  return (
    <>
      <AppBar
        app="pm-audit-ui"
        version={appVersion.version}
        context={<SnapshotPicker />}
        tools={
          <>
            <ViewsMenu />
            <BasketToggle />
            <ExplainToggle />
          </>
        }
        help={<HelpToggle open={helpOpen} onClick={toggleHelp} />}
        connection={{ state: CONNECTION_BADGE[connection], detail: "pm-api-gwy" }}
        identity={{
          id: gatewayId,
          role: "ADMIN",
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
