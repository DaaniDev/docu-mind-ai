import { cx } from "../../lib/cx";
import { ChevronDown } from "lucide-react";
import { useEffect, useRef } from "react";
import { pageLabel } from "../../lib/format";
import type { Source } from "../../types/api";

import { CitationMarker } from "./AnswerText";

interface Props {
  sources: Source[];
  expanded: ReadonlySet<number>;
  active: number | null;
  hovered: number | null;
  /** Changes each time a citation is clicked so the highlight sweep replays */
  pulse: number;
  onToggle: (n: number) => void;
  onActivate: (n: number) => void;
}

export function SourceList({ sources, expanded, active, hovered, pulse, onToggle, onActivate }: Props) {
  const cited = sources.filter((s) => s.cited);
  const heading =
    cited.length > 0
      ? `Sources (${cited.length})`
      : `Passages used (${sources.length}). The answer didn't cite them individually.`;

  return (
    <section aria-label="Sources" className="mt-5">
      <h3 className="text-xs font-semibold text-ink-soft">{heading}</h3>
      <ol className="mt-2 divide-y divide-rule border-y border-rule">
        {sources.map((s) => (
          <SourceItem
            key={s.index}
            source={s}
            open={expanded.has(s.index)}
            active={active === s.index}
            hovered={hovered === s.index}
            pulse={active === s.index ? pulse : 0}
            onToggle={() => onToggle(s.index)}
            onActivate={() => onActivate(s.index)}
          />
        ))}
      </ol>
    </section>
  );
}

function SourceItem({
  source,
  open,
  active,
  hovered,
  pulse,
  onToggle,
  onActivate,
}: {
  source: Source;
  open: boolean;
  active: boolean;
  hovered: boolean;
  pulse: number;
  onToggle: () => void;
  onActivate: () => void;
}) {
  const ref = useRef<HTMLLIElement>(null);
  const page = pageLabel(source.page);

  useEffect(() => {
    if (pulse && ref.current) {
      ref.current.scrollIntoView({ block: "nearest", behavior: "smooth" });
    }
  }, [pulse]);

  return (
    <li
      ref={ref}
      className={cx("transition-colors", hovered && !active && "bg-mark-soft/40")}
    >
      <div className="flex items-start gap-3 py-2.5 pr-1">
        <CitationMarker n={source.index} active={active} onClick={onActivate} size="list" />
        <button
          type="button"
          onClick={onToggle}
          aria-expanded={open}
          className="flex min-w-0 flex-1 items-start gap-2 text-left"
        >
          <span className="min-w-0 flex-1">
            <span className="block truncate text-sm font-medium text-ink" title={source.filename}>
              {source.filename}
              {page && <span className="font-normal text-ink-soft">, {page}</span>}
            </span>
            {!open && (
              <span className="mt-0.5 line-clamp-1 font-serif text-sm text-ink-soft">
                {source.excerpt}
              </span>
            )}
          </span>
          <ChevronDown
            aria-hidden
            className={cx(
              "mt-0.5 size-4 shrink-0 text-ink-faint transition-transform",
              open && "rotate-180",
            )}
          />
        </button>
      </div>
      {open && (
        <blockquote className="mb-3 ml-8 border-l-2 border-mark pl-4 font-serif text-[0.9375rem] leading-[1.7] text-ink">
          <span key={pulse} className={cx(pulse > 0 && "highlighted animate-sweep")}>
            {source.excerpt}
          </span>
        </blockquote>
      )}
    </li>
  );
}
