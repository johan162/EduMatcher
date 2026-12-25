import { SettingsChoice } from "../../shell/SettingsMenu.js";
import { MAX_LEVELS_ORDER, usePrefsStore } from "../../store/usePrefsStore.js";

const LEVELS = MAX_LEVELS_ORDER.map((levels) => ({
  value: levels,
  label: levels === "fit" ? "Fit" : String(levels),
}));

/** pm-book-ui's own settings: how many price levels, and zebra rows. */
export function BookSettings() {
  const { maxLevels, setMaxLevels, zebra, setZebra } = usePrefsStore();
  return (
    <>
      <SettingsChoice label="Max levels" options={LEVELS} value={maxLevels} onChange={setMaxLevels} />
      <div className="ms-setting">
        <label className="ms-check">
          <input type="checkbox" checked={zebra} onChange={() => setZebra(!zebra)} />
          Zebra rows
        </label>
      </div>
    </>
  );
}
