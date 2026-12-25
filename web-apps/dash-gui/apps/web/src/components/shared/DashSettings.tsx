import { SettingsChoice } from "../../shell/SettingsMenu.js";
import { usePrefsStore, type StatColorMode } from "../../store/usePrefsStore.js";

const STAT_MODES: { value: StatColorMode; label: string }[] = [
  { value: "value", label: "Value" },
  { value: "background", label: "Background" },
];

/** pm-dash-ui's own setting (design D1.5): how stat tiles show their threshold colour. */
export function DashSettings() {
  const { statColorMode, setStatColorMode } = usePrefsStore();
  return (
    <SettingsChoice
      label="Stat tile colour"
      options={STAT_MODES}
      value={statColorMode}
      onChange={setStatColorMode}
    />
  );
}
