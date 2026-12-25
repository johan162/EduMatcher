import { useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { STARTER_VIEWS, useSavedViewsStore, viewPath } from "@/store/useSavedViewsStore";

/** The top bar's saved views: the journeys' starters, the user's own, and "save this view". */
export function ViewsMenu() {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const { views, save, remove } = useSavedViewsStore();
  const location = useLocation();
  const here = viewPath(location.pathname, location.search);
  const close = () => setOpen(false);
  return (
    <div className="relative">
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="ms-tool">
        Views
      </button>
      {open && (
        <div role="dialog" aria-label="Saved views" className="absolute right-0 top-[34px] z-50 w-80 whitespace-normal space-y-2 rounded border border-line bg-panel p-3 text-xs shadow-lg">
          <h2 className="font-semibold">Starter views</h2>
          <ul>
            {STARTER_VIEWS.map((v) => (
              <li key={v.name}>
                <Link to={v.path} onClick={close} className="underline">
                  {v.name}
                </Link>
              </li>
            ))}
          </ul>
          <h2 className="font-semibold">Saved in this browser</h2>
          {views.length === 0 ? (
            <p className="text-fg-dim">None yet.</p>
          ) : (
            <ul>
              {views.map((v) => (
                <li key={v.name} className="flex items-center gap-2">
                  <Link to={v.path} onClick={close} className="min-w-0 flex-1 truncate underline">
                    {v.name}
                  </Link>
                  <button type="button" aria-label={`Delete ${v.name}`} onClick={() => remove(v.name)} className="text-fg-dim hover:text-ask">
                    ×
                  </button>
                </li>
              ))}
            </ul>
          )}
          <form
            className="flex items-center gap-1"
            onSubmit={(e) => {
              e.preventDefault();
              if (name.trim()) save(name, here);
              setName("");
            }}
          >
            <label htmlFor="view-name" className="text-fg-dim">
              Name
            </label>
            <input id="view-name" value={name} onChange={(e) => setName(e.target.value)} maxLength={80} className="min-w-0 flex-1 rounded border border-line bg-raised px-1" />
            <button type="submit" className="rounded bg-raised px-2 py-0.5 hover:bg-elevated">
              Save this view
            </button>
          </form>
          <p className="text-fg-faint">A view keeps the workspace, its filter and layout; not the snapshot or the key.</p>
        </div>
      )}
    </div>
  );
}
