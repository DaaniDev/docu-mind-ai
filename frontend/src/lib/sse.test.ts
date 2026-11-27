import { describe, expect, it } from "vitest";
import { SseParser } from "./sse";

describe("SseParser", () => {
  it("parses named events with JSON data", () => {
    const p = new SseParser();
    const events = p.push('event: token\ndata: {"text":"Hi"}\n\nevent: done\ndata: {}\n\n');
    expect(events).toEqual([
      { event: "token", data: '{"text":"Hi"}' },
      { event: "done", data: "{}" },
    ]);
  });

  it("handles events split across arbitrary chunk boundaries", () => {
    const p = new SseParser();
    const stream = 'event: token\ndata: {"text":"Hello"}\n\nevent: token\ndata: {"text":" world"}\n\n';
    const out = [];
    for (const ch of stream) out.push(...p.push(ch));
    expect(out.map((e) => e.data)).toEqual(['{"text":"Hello"}', '{"text":" world"}']);
  });

  it("accepts CRLF and CR line endings, including CRLF split between chunks", () => {
    const p = new SseParser();
    const out = [
      ...p.push("event: a\r"),
      ...p.push("\ndata: 1\r\n\r"),
      ...p.push("\nevent: b\rdata: 2\r\r"),
      ...p.flush(),
    ];
    expect(out).toEqual([
      { event: "a", data: "1" },
      { event: "b", data: "2" },
    ]);
  });

  it("joins multi-line data and ignores comments and unknown fields", () => {
    const p = new SseParser();
    const out = p.push(": keep-alive\nid: 7\ndata: line one\ndata: line two\nretry: 10\n\n");
    expect(out).toEqual([{ event: "message", data: "line one\nline two" }]);
  });

  it("does not emit events without data and resets the name between events", () => {
    const p = new SseParser();
    expect(p.push("event: ping\n\n")).toEqual([]);
    expect(p.push("data: x\n\n")).toEqual([{ event: "message", data: "x" }]);
  });

  it("flushes a final event that has no trailing blank line", () => {
    const p = new SseParser();
    expect(p.push("event: done\ndata: {}")).toEqual([]);
    expect(p.flush()).toEqual([{ event: "done", data: "{}" }]);
  });
});
