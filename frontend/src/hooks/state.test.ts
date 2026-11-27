import { describe, expect, it } from "vitest";
import type { ChatResponse, ServerConfig } from "../types/api";
import { type AssistantMessage, type Message, buildHistory, chatReducer } from "./useChat";
import { validateFile } from "./useDocuments";
import { parseProviders } from "../lib/providers";
import { resolveSettings } from "./useSettings";

const CONFIG: ServerConfig = {
  environment: "local",
  default_provider: "ollama",
  providers: [
    { name: "ollama", configured: true, model: "llama3.2" },
    { name: "gemini", configured: false, model: "gemini-3.5-flash-lite" },
  ],
  model_selection: true,
  user_api_keys: true,
  max_upload_mb: 50,
  max_files_per_session: 5,
  allowed_extensions: [".pdf", ".txt", ".md"],
  max_pdf_pages: 2000,
  max_passages_per_document: 12000,
  retrieval: { top_k: 5, max_top_k: 20, threshold: 0.25, modes: ["semantic"], reranking: false },
  chunking: {
    strategy: "sentence",
    chunk_size: 800,
    overlap: 120,
    strategies: ["fixed", "overlap", "sentence"],
    min_chunk_size: 100,
    max_chunk_size: 4000,
  },
};

const RESPONSE: ChatResponse = {
  answer: "It is fast [1].",
  grounded: true,
  sources: [],
  standalone_question: null,
  provider: "ollama",
  model: "llama3.2",
  latency: { embed_ms: 1, search_ms: 1, condense_ms: 0, generation_ms: 2, total_ms: 4 },
  debug: null,
};

function assistant(id: string, patch: Partial<AssistantMessage> = {}): AssistantMessage {
  return {
    id,
    role: "assistant",
    content: "",
    status: "searching",
    candidates: [],
    standaloneQuestion: null,
    response: null,
    error: null,
    request: {},
    ...patch,
  };
}

describe("chatReducer", () => {
  it("streams tokens and replaces them with the authoritative answer on done", () => {
    let s: Message[] = chatReducer([], {
      type: "start",
      user: { id: "u1", role: "user", content: "Is FAISS fast?" },
      assistant: assistant("a1"),
    });
    s = chatReducer(s, { type: "retrieved", id: "a1", sources: [], standalone: null });
    s = chatReducer(s, { type: "token", id: "a1", text: "It is " });
    s = chatReducer(s, { type: "token", id: "a1", text: "fast" });
    expect((s[1] as AssistantMessage).content).toBe("It is fast");
    expect((s[1] as AssistantMessage).status).toBe("streaming");
    s = chatReducer(s, { type: "done", id: "a1", response: RESPONSE });
    expect(s[1]).toMatchObject({ status: "done", content: "It is fast [1].", response: RESPONSE });
  });

  it("stop only affects an answer that is still running", () => {
    const done = [assistant("a1", { status: "done", response: RESPONSE })];
    expect(chatReducer(done, { type: "stop", id: "a1" })[0]).toMatchObject({ status: "done" });
    const running = [assistant("a2", { status: "streaming" })];
    expect(chatReducer(running, { type: "stop", id: "a2" })[0]).toMatchObject({ status: "stopped" });
  });
});

describe("buildHistory", () => {
  it("includes only completed exchanges, using the final answer text", () => {
    const messages: Message[] = [
      { id: "u1", role: "user", content: "First?" },
      assistant("a1", { status: "done", content: "partial", response: RESPONSE }),
      { id: "u2", role: "user", content: "Second?" },
      assistant("a2", { status: "error", error: "boom" }),
      { id: "u3", role: "user", content: "Third?" },
      assistant("a3", { status: "stopped", content: "half an answ" }),
    ];
    expect(buildHistory(messages)).toEqual([
      { role: "user", content: "First?" },
      { role: "assistant", content: "It is fast [1]." },
    ]);
  });

  it("keeps at most the last 10 turns", () => {
    const messages: Message[] = [];
    for (let i = 0; i < 8; i++) {
      messages.push({ id: `u${i}`, role: "user", content: `q${i}` });
      messages.push(assistant(`a${i}`, { status: "done", response: RESPONSE }));
    }
    const history = buildHistory(messages);
    expect(history).toHaveLength(10);
    expect(history[0]).toEqual({ role: "user", content: "q3" });
  });
});

describe("resolveSettings", () => {
  const BOTH = ["gemini", "ollama"] as const;

  it("falls back to server defaults", () => {
    expect(resolveSettings(CONFIG, {}, false, false, BOTH)).toMatchObject({
      provider: "ollama",
      model: null,
      topK: 5,
      threshold: 0.25,
      mode: "semantic",
      rerank: false,
      chunking: { strategy: "sentence", chunk_size: 800, overlap: 120 },
    });
  });

  it("uses Gemini when Ollama is hidden, even if the server's default is Ollama", () => {
    expect(resolveSettings(CONFIG, {}, false).provider).toBe("gemini");
    expect(resolveSettings(CONFIG, { provider: "ollama" }, false).provider).toBe("gemini");
  });

  it("lets users pick Gemini without a server key when they may bring their own", () => {
    expect(resolveSettings(CONFIG, { provider: "gemini" }, false, false, BOTH).provider).toBe("gemini");
    const noByok = { ...CONFIG, user_api_keys: false };
    expect(resolveSettings(noByok, { provider: "gemini" }, false, false, BOTH).provider).toBe("ollama");
  });

  it("drops the model override when the server disables model selection", () => {
    const o = { provider: "ollama" as const, model: "qwen2.5:7b" };
    expect(resolveSettings(CONFIG, o, false, false, BOTH).model).toBe("qwen2.5:7b");
    expect(resolveSettings({ ...CONFIG, model_selection: false }, o, false, false, BOTH).model).toBeNull();
  });

  it("lets users with their own Gemini key choose the model even when the server locks it", () => {
    const locked = { ...CONFIG, model_selection: false };
    const o = { provider: "gemini" as const, model: "gemini-3.6-flash" };
    expect(resolveSettings(locked, o, false, false).model).toBeNull();
    expect(resolveSettings(locked, o, false, true).model).toBe("gemini-3.6-flash");
  });

  it("never enables features the server doesn't offer and clamps numbers", () => {
    const s = resolveSettings(CONFIG, { mode: "hybrid", rerank: true, topK: 99, threshold: 2 }, true);
    expect(s).toMatchObject({ mode: "semantic", rerank: false, topK: 20, threshold: 1, developerMode: true });
  });
});

describe("parseProviders", () => {
  it("defaults to Gemini only and accepts a comma-separated list", () => {
    expect(parseProviders(undefined)).toEqual(["gemini"]);
    expect(parseProviders("ollama, Gemini")).toEqual(["gemini", "ollama"]);
    expect(parseProviders("OLLAMA")).toEqual(["ollama"]);
    expect(parseProviders("nonsense")).toEqual(["gemini"]);
  });
});

describe("validateFile", () => {
  const file = (name: string, size: number) => new File([new Uint8Array(size)], name);

  it("accepts supported files within limits", () => {
    expect(validateFile(file("notes.md", 10), CONFIG, 1)).toBeNull();
    expect(validateFile(file("Report.PDF", 10), CONFIG, 1)).toBeNull();
  });

  it("explains each rejection", () => {
    expect(validateFile(file("a.docx", 10), CONFIG, 1)).toBe("Only PDF, TXT, MD files are supported.");
    expect(validateFile(file("a.txt", 0), CONFIG, 1)).toBe("This file is empty.");
    expect(validateFile(file("a.txt", 51 * 1024 * 1024), CONFIG, 1)).toMatch(/limit is 50 MB/);
    expect(validateFile(file("a.txt", 10), CONFIG, 0)).toMatch(/up to 5 files/);
  });
});
