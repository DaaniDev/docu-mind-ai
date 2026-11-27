import { cx } from "../../lib/cx";
import { CircleSlash, RotateCw, SearchX, SlidersHorizontal } from "lucide-react";
import { memo, useCallback, useMemo, useState } from "react";
import type { AssistantMessage, UserMessage } from "../../hooks/useChat";
import { formatMs, plural } from "../../lib/format";
import { Spinner } from "../ui";
import { AnswerText } from "./AnswerText";
import { SourceList } from "./SourceList";

interface Props {
  question: UserMessage;
  answer: AssistantMessage;
  hasDocuments: boolean;
  inspected: boolean;
  developerMode: boolean;
  onInspect: (id: string) => void;
  onRetry: (question: string) => void;
  canRetry: boolean;
}

export const Exchange = memo(function Exchange({
  question,
  answer,
  hasDocuments,
  inspected,
  developerMode,
  onInspect,
  onRetry,
  canRetry,
}: Props) {
  const [active, setActive] = useState<number | null>(null);
  const [hovered, setHovered] = useState<number | null>(null);
  const [expanded, setExpanded] = useState<Set<number>>(new Set());
  const [pulse, setPulse] = useState(0);

  const response = answer.response;
  const sources = useMemo(() => response?.sources ?? [], [response]);
  const done = answer.status === "done";
  const notFound = done && response !== null && !response.grounded;
  const streaming = answer.status === "streaming" || answer.status === "searching";
  const citable = useMemo(
    () => (done ? sources : answer.candidates).map((s) => s.index),
    [done, sources, answer.candidates],
  );

  const cite = useCallback(
    (n: number) => {
      if (!done) return; // the source list appears once the answer is complete
      setActive(n);
      setExpanded((s) => new Set(s).add(n));
      setPulse((p) => p + 1);
    },
    [done],
  );

  const toggle = useCallback((n: number) => {
    setExpanded((s) => {
      const next = new Set(s);
      if (next.has(n)) next.delete(n);
      else next.add(n);
      return next;
    });
  }, []);

  return (
    <article
      className={cx(
        "relative border-b border-rule py-7 first:pt-2",
        inspected && developerMode && "before:absolute before:top-7 before:bottom-7 before:-left-4 before:w-0.5 before:rounded-full before:bg-lamp-500 sm:before:-left-6",
      )}
    >
      <h2 className="text-lg font-semibold text-ink [overflow-wrap:anywhere]">{question.content}</h2>
      {answer.standaloneQuestion && (
        <p className="mt-1 text-xs text-ink-faint">
          Searched as: <span className="text-ink-soft">{answer.standaloneQuestion}</span>
        </p>
      )}

      <div className="mt-3">
        {answer.status === "searching" && (
          <p className="flex items-center gap-2 text-sm text-ink-soft">
            <Spinner /> Searching your documents
          </p>
        )}

        {answer.status === "streaming" && answer.content === "" && (
          <p className="flex items-center gap-2 text-sm text-ink-soft">
            <Spinner /> Reading {plural(answer.candidates.length, "passage")} from{" "}
            {describeFiles(answer.candidates.map((c) => c.filename))}
          </p>
        )}

        {notFound ? (
          <div className="flex gap-3 rounded-md bg-lamp-100/70 px-4 py-3">
            <SearchX className="mt-1 size-5 shrink-0 text-lamp-700" aria-hidden />
            <div>
              <p className="font-serif text-read text-ink">{answer.content}</p>
              {hasDocuments && (
                <p className="mt-1 text-sm text-ink-soft">
                  Nothing in the selected documents matched closely enough. Try different wording,
                  include more documents, or lower the similarity threshold in settings.
                </p>
              )}
            </div>
          </div>
        ) : (
          answer.content && (
            <AnswerText
              text={answer.content}
              citable={citable}
              active={active}
              streaming={answer.status === "streaming"}
              onCite={cite}
              onHover={done ? setHovered : undefined}
            />
          )
        )}

        {answer.status === "stopped" && (
          <p className="mt-2 flex items-center gap-1.5 text-sm text-ink-faint">
            <CircleSlash className="size-4" aria-hidden />
            {answer.content ? "Stopped before the answer finished." : "Stopped."}
          </p>
        )}

        {answer.status === "error" && (
          <div role="alert" className="rounded-md bg-alert-soft px-4 py-3 text-sm text-alert">
            <p className="font-medium">The answer couldn't be generated.</p>
            <p className="mt-0.5">{answer.error}</p>
            {canRetry && (
              <button
                type="button"
                onClick={() => onRetry(question.content)}
                className="mt-2 inline-flex items-center gap-1.5 font-medium underline-offset-2 hover:underline"
              >
                <RotateCw className="size-3.5" aria-hidden /> Ask again
              </button>
            )}
          </div>
        )}

        {done && !notFound && sources.length > 0 && (
          <SourceList
            sources={sources}
            expanded={expanded}
            active={active}
            hovered={hovered}
            pulse={pulse}
            onToggle={toggle}
            onActivate={cite}
          />
        )}
      </div>

      {(done || answer.status === "stopped" || answer.status === "error") && (
        <footer className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-ink-faint">
          {response?.model && <span>{response.model}</span>}
          {response && <span className="tabular">{formatMs(response.latency.total_ms)}</span>}
          {developerMode && response && (
            <button
              type="button"
              onClick={() => onInspect(answer.id)}
              className={cx(
                "inline-flex items-center gap-1 rounded-sm font-medium hover:text-ink",
                inspected ? "text-lamp-700" : "text-ink-soft",
              )}
            >
              <SlidersHorizontal className="size-3.5" aria-hidden />
              {inspected ? "Inspecting" : "Inspect retrieval"}
            </button>
          )}
        </footer>
      )}
      {streaming && <span className="sr-only" aria-live="polite">Answer in progress</span>}
    </article>
  );
});

function describeFiles(names: string[]): string {
  const unique = [...new Set(names)];
  if (unique.length === 0) return "your documents";
  if (unique.length === 1) return unique[0]!;
  if (unique.length === 2) return `${unique[0]} and ${unique[1]}`;
  return `${unique[0]} and ${unique.length - 1} other files`;
}
