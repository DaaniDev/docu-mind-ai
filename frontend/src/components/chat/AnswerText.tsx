import { cx } from "../../lib/cx";
import { memo, useMemo } from "react";
import Markdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import { citationFromHref, linkifyCitations } from "../../lib/citations";


interface Props {
  text: string;
  /** Source numbers that exist for this answer; other [n] stay plain text */
  citable: number[];
  active: number | null;
  streaming?: boolean;
  onCite: (n: number) => void;
  onHover?: (n: number | null) => void;
}

export const AnswerText = memo(function AnswerText({
  text,
  citable,
  active,
  streaming,
  onCite,
  onHover,
}: Props) {
  const markdown = useMemo(() => linkifyCitations(text, new Set(citable)), [text, citable]);

  const components = useMemo<Components>(
    () => ({
      a({ href, children, node: _node, ...rest }) {
        const n = citationFromHref(href);
        if (n === null) {
          return (
            <a href={href} target="_blank" rel="noreferrer noopener" {...rest}>
              {children}
            </a>
          );
        }
        return (
          <CitationMarker
            n={n}
            active={active === n}
            onClick={() => onCite(n)}
            onHover={onHover}
          />
        );
      },
      // Images in model output are never fetched (no tracking pixels, no broken frames).
      img: ({ alt }) => <span>{alt}</span>,
    }),
    [active, onCite, onHover],
  );

  return (
    <div className={cx("answer", streaming && "streaming")}>
      <Markdown remarkPlugins={[remarkGfm]} components={components}>
        {markdown}
      </Markdown>
    </div>
  );
});

export function CitationMarker({
  n,
  active,
  onClick,
  onHover,
  size = "inline",
}: {
  n: number;
  active?: boolean;
  onClick?: () => void;
  onHover?: (n: number | null) => void;
  size?: "inline" | "list";
}) {
  return (
    <button
      type="button"
      data-cite={n}
      aria-label={`Source ${n}`}
      aria-pressed={active}
      onClick={onClick}
      onMouseEnter={() => onHover?.(n)}
      onMouseLeave={() => onHover?.(null)}
      onFocus={() => onHover?.(n)}
      onBlur={() => onHover?.(null)}
      className={cx(
        "tabular inline-flex items-center justify-center rounded-[3px] font-sans font-semibold",
        "transition-colors",
        size === "inline"
          ? "mx-[0.1em] h-[1.3em] min-w-[1.3em] -translate-y-[0.1em] px-[0.3em] align-middle text-[0.68em]"
          : "h-5 min-w-5 px-1 text-[0.6875rem]",
        active
          ? "bg-lamp-900 text-mark"
          : "bg-mark text-lamp-950 hover:bg-[#ead061]",
      )}
    >
      {n}
    </button>
  );
}
