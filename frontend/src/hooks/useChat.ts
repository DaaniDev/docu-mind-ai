import { useCallback, useEffect, useReducer, useRef } from "react";
import { type ApiClient, isAbort, messageOf } from "../lib/api";
import { readJson, removeKey, writeJson } from "../lib/storage";
import type { ChatRequest, ChatResponse, ChatTurn, Source } from "../types/api";

export interface UserMessage {
  id: string;
  role: "user";
  content: string;
}

export type AssistantStatus = "searching" | "streaming" | "done" | "error" | "stopped";

export interface AssistantMessage {
  id: string;
  role: "assistant";
  /** Streamed text until `done`, then the authoritative answer */
  content: string;
  status: AssistantStatus;
  /** Passages sent to the model (from the `retrieved` event), shown while streaming */
  candidates: Source[];
  standaloneQuestion: string | null;
  response: ChatResponse | null;
  error: string | null;
  request: Pick<ChatRequest, "provider" | "model" | "top_k" | "threshold" | "debug">;
}

export type Message = UserMessage | AssistantMessage;

type Action =
  | { type: "start"; user: UserMessage; assistant: AssistantMessage }
  | { type: "retrieved"; id: string; sources: Source[]; standalone: string | null }
  | { type: "token"; id: string; text: string }
  | { type: "done"; id: string; response: ChatResponse }
  | { type: "fail"; id: string; error: string }
  | { type: "stop"; id: string }
  | { type: "reset"; messages: Message[] };

function patch(messages: Message[], id: string, fn: (m: AssistantMessage) => AssistantMessage) {
  return messages.map((m) => (m.id === id && m.role === "assistant" ? fn(m) : m));
}

export function chatReducer(state: Message[], action: Action): Message[] {
  switch (action.type) {
    case "start":
      return [...state, action.user, action.assistant];
    case "retrieved":
      return patch(state, action.id, (m) => ({
        ...m,
        status: "streaming",
        candidates: action.sources,
        standaloneQuestion: action.standalone,
      }));
    case "token":
      return patch(state, action.id, (m) => ({
        ...m,
        status: "streaming",
        content: m.content + action.text,
      }));
    case "done":
      return patch(state, action.id, (m) => ({
        ...m,
        status: "done",
        content: action.response.answer,
        response: action.response,
        standaloneQuestion: action.response.standalone_question,
      }));
    case "fail":
      return patch(state, action.id, (m) => ({ ...m, status: "error", error: action.error }));
    case "stop":
      return patch(state, action.id, (m) =>
        m.status === "searching" || m.status === "streaming" ? { ...m, status: "stopped" } : m,
      );
    case "reset":
      return action.messages;
  }
}

const MAX_HISTORY_TURNS = 10;
const MAX_STORED_MESSAGES = 60;

/** Previous completed exchanges, oldest first, for follow-up question rewriting. */
export function buildHistory(messages: Message[]): ChatTurn[] {
  const turns: ChatTurn[] = [];
  for (let i = 0; i < messages.length - 1; i++) {
    const q = messages[i];
    const a = messages[i + 1];
    if (q?.role === "user" && a?.role === "assistant" && a.status === "done" && a.response) {
      turns.push({ role: "user", content: q.content.slice(0, 8000) });
      turns.push({ role: "assistant", content: a.response.answer.slice(0, 8000) });
    }
  }
  return turns.slice(-MAX_HISTORY_TURNS);
}

/** Restored chats can't resume a stream that was cut off by a reload. */
function restore(messages: Message[]): Message[] {
  return messages.map((m) =>
    m.role === "assistant" && (m.status === "searching" || m.status === "streaming")
      ? { ...m, status: "stopped" }
      : m,
  );
}

let counter = 0;
const uid = () => `${Date.now().toString(36)}-${(counter++).toString(36)}`;

export interface SendOptions {
  provider: ChatRequest["provider"];
  model: string | null;
  topK: number;
  threshold: number;
  docIds: string[] | undefined;
  debug: boolean;
  /** The user's own Gemini key, sent with this request only */
  geminiKey: string | null;
}

export function useChat(client: ApiClient, sessionId: string) {
  const key = `documind.chat.${sessionId}`;
  const [messages, dispatch] = useReducer(chatReducer, key, (k) =>
    restore(readJson<Message[]>(k, [])),
  );
  const controller = useRef<AbortController | null>(null);
  const activeId = useRef<string | null>(null);

  useEffect(() => {
    dispatch({ type: "reset", messages: restore(readJson<Message[]>(key, [])) });
  }, [key]);

  useEffect(() => {
    const busy = messages.some(
      (m) => m.role === "assistant" && (m.status === "searching" || m.status === "streaming"),
    );
    if (!busy) writeJson(key, messages.slice(-MAX_STORED_MESSAGES));
  }, [key, messages]);

  const isBusy = messages.some(
    (m) => m.role === "assistant" && (m.status === "searching" || m.status === "streaming"),
  );

  const send = useCallback(
    async (question: string, opts: SendOptions) => {
      const text = question.trim();
      if (!text || controller.current) return;
      const request: ChatRequest = {
        question: text,
        history: buildHistory(messages),
        top_k: opts.topK,
        threshold: opts.threshold,
        provider: opts.provider,
        debug: opts.debug,
        ...(opts.model ? { model: opts.model } : {}),
        ...(opts.docIds ? { doc_ids: opts.docIds } : {}),
      };
      const user: UserMessage = { id: uid(), role: "user", content: text };
      const assistant: AssistantMessage = {
        id: uid(),
        role: "assistant",
        content: "",
        status: "searching",
        candidates: [],
        standaloneQuestion: null,
        response: null,
        error: null,
        request: {
          provider: request.provider,
          model: request.model,
          top_k: request.top_k,
          threshold: request.threshold,
          debug: request.debug,
        },
      };
      dispatch({ type: "start", user, assistant });

      const abort = new AbortController();
      controller.current = abort;
      activeId.current = assistant.id;
      try {
        const final = await client.chatStream(
          request,
          (event) => {
            if (event.event === "retrieved") {
              dispatch({
                type: "retrieved",
                id: assistant.id,
                sources: event.data.sources,
                standalone: event.data.standalone_question,
              });
            } else if (event.event === "token") {
              dispatch({ type: "token", id: assistant.id, text: event.data.text });
            }
          },
          { signal: abort.signal, geminiKey: opts.geminiKey },
        );
        dispatch({ type: "done", id: assistant.id, response: final });
      } catch (exc) {
        if (isAbort(exc)) dispatch({ type: "stop", id: assistant.id });
        else dispatch({ type: "fail", id: assistant.id, error: messageOf(exc) });
      } finally {
        controller.current = null;
        activeId.current = null;
      }
    },
    [client, messages],
  );

  const stop = useCallback(() => controller.current?.abort(), []);

  const clear = useCallback(() => {
    controller.current?.abort();
    dispatch({ type: "reset", messages: [] });
    removeKey(key);
  }, [key]);

  useEffect(() => () => controller.current?.abort(), []);

  return { messages, send, stop, clear, isBusy };
}
