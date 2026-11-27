import { describe, expect, it, vi } from "vitest";
import type { ChatResponse, StreamEvent } from "../types/api";
import { ApiClient, ApiError, errorFromBody } from "./api";

const DONE: ChatResponse = {
  answer: "FAISS is fast [1].",
  grounded: true,
  sources: [],
  standalone_question: null,
  provider: "ollama",
  model: "llama3.2",
  latency: { embed_ms: 1, search_ms: 1, condense_ms: 0, generation_ms: 5, total_ms: 7 },
  debug: null,
};

function sseResponse(chunks: string[], init: ResponseInit = {}) {
  const encoder = new TextEncoder();
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const c of chunks) controller.enqueue(encoder.encode(c));
      controller.close();
    },
  });
  return new Response(body, { status: 200, headers: { "Content-Type": "text/event-stream" }, ...init });
}

function client(fetchImpl: typeof fetch) {
  return new ApiClient({ sessionId: "session-aaaaaaaa", baseUrl: "http://api.test", fetchImpl });
}

const body = { question: "q", history: [] };

describe("errorFromBody", () => {
  it("reads the app error shape", () => {
    const e = errorFromBody(503, { error: { code: "service_unavailable", message: "Ollama is down" } });
    expect(e).toMatchObject({ status: 503, code: "service_unavailable", message: "Ollama is down" });
  });

  it("reads FastAPI validation errors and names the field", () => {
    const e = errorFromBody(422, {
      detail: [{ loc: ["body", "question"], msg: "String should have at least 1 character" }],
    });
    expect(e.message).toBe("question: String should have at least 1 character");
  });

  it("falls back to a status message for non-JSON bodies", () => {
    expect(errorFromBody(418, null).message).toBe("The server responded with status 418.");
  });

  it("explains proxy gateway errors instead of showing a bare status", () => {
    const e = errorFromBody(502, null);
    expect(e.code).toBe("unreachable");
    expect(e.message).toMatch(/can't reach the API on port 8000/);
  });
});

describe("ApiClient", () => {
  it("sends the session header on every request", async () => {
    const fetchImpl = vi.fn(async () => Response.json({ documents: [], max_files: 5 }));
    await client(fetchImpl as unknown as typeof fetch).listDocuments();
    const [url, init] = fetchImpl.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("http://api.test/api/documents");
    expect((init.headers as Record<string, string>)["X-Session-ID"]).toBe("session-aaaaaaaa");
  });

  it("uses the new session ID after switchSession", async () => {
    const fetchImpl = vi.fn(async () => Response.json({ documents: [], max_files: 5 }));
    const c = client(fetchImpl as unknown as typeof fetch);
    c.switchSession("session-bbbbbbbb");
    await c.listDocuments();
    const init = (fetchImpl.mock.calls[0] as unknown as [string, RequestInit])[1];
    expect((init.headers as Record<string, string>)["X-Session-ID"]).toBe("session-bbbbbbbb");
  });

  it("sends the user's Gemini key only with chat and Gemini model-list requests", async () => {
    const fetchImpl = vi.fn(async (url: string) =>
      url.endsWith("/api/chat/stream")
        ? sseResponse([`event: done\ndata: ${JSON.stringify(DONE)}\n\n`])
        : Response.json({ provider: "gemini", default_model: "m", models: [], documents: [], max_files: 5 }),
    );
    const c = client(fetchImpl as unknown as typeof fetch);
    const key = "AIzaSyUserOwnKey_0123456789abcdefghij";
    await c.chatStream(body, () => {}, { geminiKey: key });
    await c.providerModels("gemini", { geminiKey: key });
    await c.providerModels("ollama", { geminiKey: key });
    await c.listDocuments();
    const sent = fetchImpl.mock.calls.map(
      (call) => ((call as unknown as [string, RequestInit])[1].headers as Record<string, string>)["X-Gemini-Key"],
    );
    expect(sent).toEqual([key, key, undefined, undefined]);
  });

  it("turns a failed connection into a readable network error", async () => {
    const fetchImpl = vi.fn(async () => {
      throw new TypeError("Failed to fetch");
    });
    await expect(client(fetchImpl as unknown as typeof fetch).config()).rejects.toMatchObject({
      code: "network_error",
    });
  });
});

describe("chatStream", () => {
  it("emits retrieved, tokens and done in order and resolves with the done payload", async () => {
    const frames = [
      'event: retrieved\ndata: {"sources": [], "standalone_question": null}\n\n',
      'event: token\ndata: {"text": "FAISS "}\n\nevent: tok',
      'en\ndata: {"text": "is fast [1]."}\n\n',
      `event: done\ndata: ${JSON.stringify(DONE)}\n\n`,
    ];
    const c = client((async () => sseResponse(frames)) as unknown as typeof fetch);
    const seen: StreamEvent[] = [];
    const final = await c.chatStream(body, (e) => seen.push(e));
    expect(seen.map((e) => e.event)).toEqual(["retrieved", "token", "token", "done"]);
    expect(seen.filter((e) => e.event === "token").map((e) => e.data.text).join("")).toBe(
      "FAISS is fast [1].",
    );
    expect(final).toEqual(DONE);
  });

  it("rejects with the server's message on an error event", async () => {
    const frames = [
      'event: token\ndata: {"text": "Par"}\n\n',
      'event: error\ndata: {"code": "service_unavailable", "message": "Gemini quota exceeded"}\n\n',
    ];
    const c = client((async () => sseResponse(frames)) as unknown as typeof fetch);
    const err = await c.chatStream(body, () => {}).catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err).toMatchObject({ code: "service_unavailable", message: "Gemini quota exceeded" });
  });

  it("rejects when the stream closes before done", async () => {
    const c = client((async () => sseResponse(['event: token\ndata: {"text": "x"}\n\n'])) as unknown as typeof fetch);
    await expect(c.chatStream(body, () => {})).rejects.toMatchObject({ code: "stream_interrupted" });
  });

  it("surfaces HTTP errors returned before the stream starts", async () => {
    const c = client((async () =>
      Response.json(
        { error: { code: "service_unavailable", message: "Gemini is not configured on the server" } },
        { status: 503 },
      )) as unknown as typeof fetch);
    await expect(c.chatStream(body, () => {})).rejects.toMatchObject({
      status: 503,
      message: "Gemini is not configured on the server",
    });
  });
});
