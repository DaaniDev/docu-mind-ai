import { cx } from "../../lib/cx";
import { ChevronDown } from "lucide-react";
import { type ReactNode, useState } from "react";
import type { AssistantMessage } from "../../hooks/useChat";
import { formatMs, pageLabel } from "../../lib/format";
import type { Latency, RetrievedChunk } from "../../types/api";
import { Switch } from "../ui";

interface Props {
  message: AssistantMessage | null;
  question: string | null;
  developerMode: boolean;
  onDeveloperMode: (on: boolean) => void;
}

const STAGES: { key: keyof Omit<Latency, "total_ms">; label: string; color: string }[] = [
  { key: "condense_ms", label: "Rewrite follow-up", color: "bg-lamp-300" },
  { key: "embed_ms", label: "Embed question", color: "bg-lamp-500" },
  { key: "search_ms", label: "Vector search", color: "bg-lamp-700" },
  { key: "generation_ms", label: "Generate answer", color: "bg-lamp-900" },
];

export function InspectorPanel({ message, question, developerMode, onDeveloperMode }: Props) {
  if (!developerMode) {
    return (
      <div className="px-5 py-6">
        <h3 className="text-sm font-semibold text-ink">See how each answer was built</h3>
        <p className="mt-1 text-sm text-ink-soft">
          Developer mode records the passages that were retrieved, their similarity scores, the
          threshold they had to clear, and how long each step took.
        </p>
        <div className="mt-4 rounded-md border border-rule px-3 py-3">
          <Switch label="Developer mode" checked={false} onChange={onDeveloperMode} />
        </div>
      </div>
    );
  }

  const response = message?.response;
  if (!message || !response) {
    return (
      <p className="px-5 py-6 text-sm text-ink-soft">
        {message && (message.status === "searching" || message.status === "streaming")
          ? "Retrieval details appear when this answer finishes."
          : "Ask a question to see its retrieval details here."}
      </p>
    );
  }

  const debug = response.debug;
  // Context is the top-ranked prefix of the retrieved list (backend select_context).
  const sentCount = debug?.context_chunks_used ?? 0;
  const cited = new Set(response.sources.filter((s) => s.cited).map((s) => s.chunk_id));

  return (
    <div className="space-y-0">
      <Block title="Question">
        <p className="text-sm text-ink">{question}</p>
        {response.standalone_question && (
          <p className="mt-2 text-xs text-ink-soft">
            Rewritten for search as{" "}
            <span className="text-ink">“{response.standalone_question}”</span>
          </p>
        )}
        <dl className="tabular mt-3 grid grid-cols-2 gap-x-4 gap-y-1.5 text-xs">
          <Fact label="Provider" value={response.provider ?? "none (no model call)"} />
          <Fact label="Model" value={response.model ?? "none"} />
          {debug && (
            <>
              <Fact label="Passages requested" value={String(debug.top_k)} />
              <Fact label="Threshold" value={debug.threshold.toFixed(2)} />
              <Fact label="Sent to the model" value={String(debug.context_chunks_used)} />
              <Fact label="Prompt size" value={`${debug.prompt_chars.toLocaleString()} chars`} />
            </>
          )}
          <Fact label="Grounded" value={response.grounded ? "Yes" : "No, not-found answer"} />
        </dl>
      </Block>

      <Block title="Timing" aside={formatMs(response.latency.total_ms)}>
        <LatencyBar latency={response.latency} />
      </Block>

      <Block
        title="Retrieved passages"
        aside={debug ? `${debug.retrieved.length} above threshold` : undefined}
      >
        {!debug ? (
          <p className="text-sm text-ink-soft">
            This answer was generated before developer mode was on. Ask again to record its
            retrieval details.
          </p>
        ) : debug.retrieved.length === 0 ? (
          <p className="text-sm text-ink-soft">
            No passage scored above {debug.threshold.toFixed(2)}, so the model was not called.
          </p>
        ) : (
          <ol className="space-y-1">
            {debug.retrieved.map((c) => (
              <ChunkRow
                key={c.chunk_id}
                chunk={c}
                threshold={debug.threshold}
                state={cited.has(c.chunk_id) ? "cited" : c.rank <= sentCount ? "used" : "retrieved"}
              />
            ))}
          </ol>
        )}
      </Block>
    </div>
  );
}

function Block({ title, aside, children }: { title: string; aside?: string; children: ReactNode }) {
  return (
    <section className="border-b border-rule px-5 py-5 last:border-b-0">
      <div className="mb-3 flex items-baseline justify-between gap-2">
        <h3 className="text-sm font-semibold text-ink">{title}</h3>
        {aside && <span className="tabular text-xs text-ink-faint">{aside}</span>}
      </div>
      {children}
    </section>
  );
}

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div className="min-w-0">
      <dt className="text-ink-faint">{label}</dt>
      <dd className="truncate text-ink" title={value}>
        {value}
      </dd>
    </div>
  );
}

function LatencyBar({ latency }: { latency: Latency }) {
  const total = Math.max(latency.total_ms, 0.001);
  const stages = STAGES.filter((s) => latency[s.key] > 0);
  return (
    <div>
      <div
        className="flex h-2.5 overflow-hidden rounded-full bg-lamp-100"
        role="img"
        aria-label={stages.map((s) => `${s.label} ${formatMs(latency[s.key])}`).join(", ")}
      >
        {stages.map((s) => (
          <div
            key={s.key}
            className={cx(s.color, "h-full")}
            style={{ width: `${Math.max((latency[s.key] / total) * 100, 1.5)}%` }}
          />
        ))}
      </div>
      <ul className="tabular mt-3 space-y-1 text-xs">
        {STAGES.map((s) => (
          <li key={s.key} className="flex items-center gap-2">
            <span aria-hidden className={cx("size-2 rounded-[2px]", s.color)} />
            <span className="flex-1 text-ink-soft">{s.label}</span>
            <span className={latency[s.key] > 0 ? "text-ink" : "text-ink-faint"}>
              {latency[s.key] > 0 ? formatMs(latency[s.key]) : "skipped"}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

const STATE_LABEL = {
  cited: "Cited",
  used: "Sent to model",
  retrieved: "Retrieved",
} as const;

function ChunkRow({
  chunk,
  threshold,
  state,
}: {
  chunk: RetrievedChunk;
  threshold: number;
  state: keyof typeof STATE_LABEL;
}) {
  const [open, setOpen] = useState(false);
  const score = Math.max(0, Math.min(1, chunk.score));
  const page = pageLabel(chunk.page);

  return (
    <li className="rounded-md border border-rule bg-sheet">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className="w-full px-3 py-2 text-left"
      >
        <div className="flex items-center gap-2">
          <span className="tabular w-5 text-xs text-ink-faint">{chunk.rank}</span>
          <span className="min-w-0 flex-1 truncate text-xs font-medium text-ink" title={chunk.filename}>
            {chunk.filename}
            {page && <span className="font-normal text-ink-soft">, {page}</span>}
          </span>
          <span
            className={cx(
              "shrink-0 rounded-sm px-1.5 py-0.5 text-[0.6875rem] font-medium",
              state === "cited" && "bg-mark text-lamp-950",
              state === "used" && "bg-lamp-100 text-lamp-900",
              state === "retrieved" && "text-ink-faint",
            )}
          >
            {STATE_LABEL[state]}
          </span>
          <ChevronDown
            aria-hidden
            className={cx("size-3.5 shrink-0 text-ink-faint transition-transform", open && "rotate-180")}
          />
        </div>
        <div className="mt-2 flex items-center gap-2 pl-7">
          <div className="relative h-1.5 flex-1 rounded-full bg-lamp-100">
            <div className="h-full rounded-full bg-lamp-700" style={{ width: `${score * 100}%` }} />
            <div
              className="absolute -top-1 h-3.5 w-px bg-alert"
              style={{ left: `${threshold * 100}%` }}
              title={`Threshold ${threshold.toFixed(2)}`}
            />
          </div>
          <span className="tabular w-10 text-right text-xs text-ink">{chunk.score.toFixed(3)}</span>
        </div>
      </button>
      {open && (
        <p className="border-t border-rule px-3 py-2.5 font-serif text-[0.8125rem] leading-relaxed whitespace-pre-wrap text-ink-soft">
          {chunk.text}
        </p>
      )}
    </li>
  );
}
