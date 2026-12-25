import { SettingsChoice } from "@/shell/SettingsMenu.js";
import { useSettingsStore, type SymbolPickerMode } from "@/store/useSettingsStore.js";

const SYMBOL_PICKER_MODES: { value: SymbolPickerMode; label: string }[] = [
  { value: "auto", label: "Auto" },
  { value: "dropdown", label: "Dropdown" },
  { value: "search", label: "Search" },
];

/**
 * pm-trading-ui's own settings (§20.3): "Confirm cancellations" (on by default;
 * when off, reversible cancels use an undo-toast, while Flatten All and the
 * kill switches still confirm), and the symbol picker's form.
 */
export function TraderSettings() {
  const s = useSettingsStore();
  return (
    <>
      <div className="ms-setting">
        <label className="ms-check">
          <input
            type="checkbox"
            checked={s.confirmCancellations}
            onChange={s.toggleConfirmCancellations}
            aria-label="Confirm order and quote cancellations"
          />
          <span>
            Confirm cancellations
            <small>
              When off (power-user), single-order cancels fire immediately with an undo-toast. Flatten All and
              kill switches always confirm.
            </small>
          </span>
        </label>
      </div>
      <SettingsChoice
        label="Symbol picker"
        options={SYMBOL_PICKER_MODES}
        value={s.symbolPickerMode}
        onChange={s.setSymbolPickerMode}
      />
      <div className="ms-setting">
        <label className="ms-check">
          Auto threshold
          <input
            type="number"
            min={1}
            value={s.symbolPickerThreshold}
            onChange={(e) => {
              const n = parseInt(e.target.value, 10);
              if (!Number.isNaN(n) && n > 0) s.setSymbolPickerThreshold(n);
            }}
            aria-label="Symbol picker auto threshold"
          />
        </label>
        <small>&quot;Auto&quot; switches to search once the symbol list reaches this length.</small>
      </div>
    </>
  );
}
