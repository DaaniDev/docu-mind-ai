import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { AssistantMessage, UserMessage } from "../../hooks/useChat";
import type { ChatResponse, Source } from "../../types/api";
import { Exchange } from "./Exchange";

const question: UserMessage = { id: "u1", role: "user", content: "How does FAISS search?" };

function source(index: number, patch: Partial<Source> = {}): Source {
  return {
    index,
    chunk_id: `c${index}`,
    doc_id: "d1",
    filename: "faiss-guide.pdf",
    page: index + 2,
    score: 0.8,
    excerpt: `Excerpt number ${index} about inner-product search.`,
    cited: true,
    ...patch,
  };
}

function answer(response: Partial<ChatResponse>, patch: Partial<AssistantMessage> = {}): AssistantMessage {
  const full: ChatResponse = {
    answer: "FAISS compares vectors by inner product [1] and supports exact search [2].",
    grounded: true,
    sources: [source(1), source(2)],
    standalone_question: null,
    provider: "ollama",
    model: "llama3.2",
    latency: { embed_ms: 3, search_ms: 1, condense_ms: 0, generation_ms: 900, total_ms: 905 },
    debug: null,
    ...response,
  };
  return {
    id: "a1",
    role: "assistant",
    content: full.answer,
    status: "done",
    candidates: [],
    standaloneQuestion: full.standalone_question,
    response: full,
    error: null,
    request: {},
    ...patch,
  };
}

function renderExchange(a: AssistantMessage, extra: Partial<Parameters<typeof Exchange>[0]> = {}) {
  return render(
    <Exchange
      question={question}
      answer={a}
      hasDocuments
      inspected={false}
      developerMode={false}
      onInspect={() => {}}
      onRetry={() => {}}
      canRetry
      {...extra}
    />,
  );
}

describe("Exchange", () => {
  it("renders citation markers that open the matching source excerpt", async () => {
    const user = userEvent.setup();
    renderExchange(answer({}));
    const sources = screen.getByRole("region", { name: "Sources" });
    expect(within(sources).getAllByText(/faiss-guide\.pdf/, { selector: "span" })).toHaveLength(2);
    expect(screen.queryByRole("blockquote")).not.toBeInTheDocument();

    const answerMarkers = screen
      .getAllByRole("button", { name: "Source 2" })
      .filter((b) => !sources.contains(b));
    expect(answerMarkers).toHaveLength(1);
    await user.click(answerMarkers[0]!);

    const quote = sources.querySelector("blockquote");
    expect(quote).toHaveTextContent("Excerpt number 2 about inner-product search.");
    expect(sources.querySelectorAll("blockquote")).toHaveLength(1);
  });

  it("shows page numbers for PDF sources", () => {
    renderExchange(answer({}));
    expect(screen.getByText(", page 3")).toBeInTheDocument();
    expect(screen.getByText(", page 4")).toBeInTheDocument();
  });

  it("presents a not-found answer without sources", () => {
    renderExchange(
      answer({
        answer: "I couldn't find this information in the uploaded documents.",
        grounded: false,
        sources: [],
        provider: null,
        model: null,
      }),
    );
    expect(screen.getByText("I couldn't find this information in the uploaded documents.")).toBeInTheDocument();
    expect(screen.getByText(/lower the similarity threshold/)).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Sources" })).not.toBeInTheDocument();
  });

  it("offers to ask again after an error", async () => {
    const user = userEvent.setup();
    const onRetry = vi.fn();
    renderExchange(answer({}, { status: "error", content: "", response: null, error: "Ollama isn't running." }), {
      onRetry,
    });
    expect(screen.getByRole("alert")).toHaveTextContent("Ollama isn't running.");
    await user.click(screen.getByRole("button", { name: /ask again/i }));
    expect(onRetry).toHaveBeenCalledWith("How does FAISS search?");
  });

  it("shows progress while the answer streams and hides sources until it finishes", () => {
    renderExchange(
      answer({}, {
        status: "streaming",
        content: "",
        response: null,
        candidates: [source(1), source(2, { filename: "notes.md", page: null })],
      }),
    );
    expect(screen.getByText(/Reading 2 passages from faiss-guide.pdf and notes.md/)).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Sources" })).not.toBeInTheDocument();
  });

  it("shows the rewritten follow-up question that was used for search", () => {
    renderExchange(answer({ standalone_question: "How does FAISS perform similarity search?" }));
    expect(screen.getByText("How does FAISS perform similarity search?")).toBeInTheDocument();
  });

  it("links to the inspector in developer mode", async () => {
    const user = userEvent.setup();
    const onInspect = vi.fn();
    renderExchange(answer({}), { developerMode: true, onInspect });
    await user.click(screen.getByRole("button", { name: /inspect retrieval/i }));
    expect(onInspect).toHaveBeenCalledWith("a1");
  });
});
