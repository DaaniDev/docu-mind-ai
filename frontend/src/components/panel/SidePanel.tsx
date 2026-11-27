import { cx } from "../../lib/cx";
import { X } from "lucide-react";
import type { ReactNode } from "react";
import { IconButton } from "../ui";

export type PanelTab = "settings" | "inspector";

export function SidePanel({
  tab,
  onTab,
  onClose,
  settings,
  inspector,
}: {
  tab: PanelTab;
  onTab: (t: PanelTab) => void;
  onClose?: () => void;
  settings: ReactNode;
  inspector: ReactNode;
}) {
  const tabs: { id: PanelTab; label: string }[] = [
    { id: "settings", label: "Settings" },
    { id: "inspector", label: "Inspector" },
  ];
  return (
    <aside className="flex h-full w-full flex-col border-l border-rule bg-sheet">
      <div className="flex h-14 shrink-0 items-end justify-between border-b border-rule px-3">
        <div role="tablist" aria-label="Panel" className="flex gap-1">
          {tabs.map((t) => (
            <button
              key={t.id}
              id={`tab-${t.id}`}
              type="button"
              role="tab"
              aria-selected={tab === t.id}
              aria-controls={`tabpanel-${t.id}`}
              onClick={() => onTab(t.id)}
              className={cx(
                "-mb-px border-b-2 px-2.5 pt-2 pb-3 text-sm font-medium transition-colors",
                tab === t.id
                  ? "border-lamp-900 text-ink"
                  : "border-transparent text-ink-faint hover:text-ink-soft",
              )}
            >
              {t.label}
            </button>
          ))}
        </div>
        {onClose && (
          <IconButton label="Close panel" onClick={onClose} className="mb-2.5 text-ink-soft hover:bg-lamp-100">
            <X className="size-4" />
          </IconButton>
        )}
      </div>
      <div
        role="tabpanel"
        id={`tabpanel-${tab}`}
        aria-labelledby={`tab-${tab}`}
        className="min-h-0 flex-1 overflow-y-auto"
      >
        {tab === "settings" ? settings : inspector}
      </div>
    </aside>
  );
}
