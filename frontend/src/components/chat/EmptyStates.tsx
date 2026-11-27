import { FilePlus2 } from "lucide-react";
import type { DocumentInfo } from "../../types/api";
import { Button } from "../ui";

export function EmptyLibrary({
  maxUploadMb,
  allowedTypes,
  onAddFiles,
}: {
  maxUploadMb: number;
  allowedTypes: string;
  onAddFiles: () => void;
}) {
  return (
    <div className="py-14 sm:py-20">
      <h2 className="max-w-[18ch] font-serif text-2xl font-semibold tracking-[-0.01em] text-ink sm:text-[2.1rem] sm:leading-[1.15]">
        Answers you can trace back to the page.
      </h2>
      <p className="mt-4 max-w-[54ch] text-base text-ink-soft">
        Add a PDF, text or Markdown file, then ask about it. DocuMind answers only from what your
        files say, marks every claim with its source, and tells you plainly when the answer
        isn't there.
      </p>
      <div className="mt-6 flex flex-wrap items-center gap-3">
        <Button tone="primary" onClick={onAddFiles} className="px-4 py-2 text-base">
          <FilePlus2 className="size-4" aria-hidden /> Add files
        </Button>
        <span className="text-sm text-ink-faint">
          {allowedTypes}, up to {maxUploadMb} MB each. You can also drop files on this page.
        </span>
      </div>

      <ol className="mt-12 grid gap-6 border-t border-rule pt-6 sm:grid-cols-3">
        {[
          ["Add files", "Text is extracted page by page and split into passages."],
          ["Ask a question", "The passages closest to your question are found and sent to the model."],
          ["Check the evidence", "Click a highlighted number to open the exact passage it came from."],
        ].map(([title, body], i) => (
          <li key={title}>
            <p className="flex items-baseline gap-2 text-sm font-semibold text-ink">
              <span className="tabular text-lamp-500">{i + 1}.</span>
              {title}
            </p>
            <p className="mt-1 text-sm text-ink-soft">{body}</p>
          </li>
        ))}
      </ol>
    </div>
  );
}

export function IndexingState({ documents }: { documents: DocumentInfo[] }) {
  const first = documents[0]!;
  const pct = Math.round(first.progress * 100);
  return (
    <div className="py-14 sm:py-20" aria-live="polite">
      <h2 className="font-serif text-xl font-semibold text-ink sm:text-2xl">
        {documents.length === 1
          ? `Indexing ${first.filename}`
          : `Indexing ${documents.length} documents`}
      </h2>
      <p className="mt-2 max-w-[54ch] text-base text-ink-soft">
        Each passage is turned into a vector so it can be found by meaning. You can ask
        questions as soon as this finishes. Large files take a few minutes on the free server.
      </p>
      <div className="mt-6 max-w-sm">
        <div className="flex justify-between text-sm text-ink-soft">
          <span className="truncate">{first.filename}</span>
          <span className="tabular">{first.queue_position > 0
              ? "Waiting in line"
              : first.chunk_count === 0
                ? "Reading the file"
                : `${pct}%`}</span>
        </div>
        <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-lamp-100">
          <div
            className="h-full rounded-full bg-lamp-700 transition-[width] duration-500"
            style={{ width: `${Math.max(pct, 2)}%` }}
          />
        </div>
      </div>
    </div>
  );
}

/** Starter prompts built from the user's own file names: real questions, sent as typed. */
export function StarterQuestions({
  documents,
  onPick,
}: {
  documents: DocumentInfo[];
  onPick: (question: string) => void;
}) {
  const first = documents[0]!;
  const name = stripExtension(first.filename);
  const prompts = [
    `Summarize the main points of ${name}.`,
    `What conclusions or recommendations does ${name} make?`,
    `List the key dates, figures and names mentioned in ${name}.`,
  ];
  if (documents.length > 1) {
    prompts.push(
      `How do ${name} and ${stripExtension(documents[1]!.filename)} differ in what they cover?`,
    );
  }

  return (
    <div className="py-14 sm:py-20">
      <h2 className="font-serif text-xl font-semibold text-ink sm:text-2xl">
        {documents.length === 1
          ? `${first.filename} is ready.`
          : `${documents.length} documents are ready.`}
      </h2>
      <p className="mt-2 max-w-[54ch] text-base text-ink-soft">
        Ask anything about {documents.length === 1 ? "it" : "them"}, or start from one of these.
        Follow-up questions keep the context of the conversation.
      </p>
      <ul className="mt-6 divide-y divide-rule border-y border-rule">
        {prompts.map((p) => (
          <li key={p}>
            <button
              type="button"
              onClick={() => onPick(p)}
              className="w-full px-1 py-3 text-left font-serif text-base text-ink transition-colors hover:bg-lamp-100/60 hover:text-lamp-900"
            >
              {p}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

function stripExtension(name: string) {
  const dot = name.lastIndexOf(".");
  return dot > 0 ? name.slice(0, dot) : name;
}
