/**
 * Incremental Server-Sent Events parser for fetch() response bodies.
 * EventSource can't send POST bodies or custom headers, so the chat stream is read manually.
 * Follows the WHATWG event-stream rules that matter here: `event:` / `data:` fields,
 * multi-line data joined with "\n", comment lines, CRLF or LF line endings.
 */
export interface RawSseEvent {
  event: string;
  data: string;
}

export class SseParser {
  private buffer = "";
  private eventName = "";
  private dataLines: string[] = [];

  /** Feed a decoded text chunk; returns every event completed by it. */
  push(chunk: string): RawSseEvent[] {
    this.buffer += chunk;
    const out: RawSseEvent[] = [];
    let newline: number;
    while ((newline = this.nextLineBreak()) !== -1) {
      let line = this.buffer.slice(0, newline);
      const skip = this.buffer[newline] === "\r" && this.buffer[newline + 1] === "\n" ? 2 : 1;
      this.buffer = this.buffer.slice(newline + skip);
      if (line.endsWith("\r")) line = line.slice(0, -1);
      const event = this.processLine(line);
      if (event) out.push(event);
    }
    return out;
  }

  /** Call when the stream ends: dispatches a final event that had no trailing blank line. */
  flush(): RawSseEvent[] {
    const out: RawSseEvent[] = [];
    if (this.buffer) {
      // Once the stream has ended, a trailing lone "\r" is a complete line break.
      const line = this.buffer.endsWith("\r") ? this.buffer.slice(0, -1) : this.buffer;
      this.buffer = "";
      const event = this.processLine(line);
      if (event) out.push(event);
    }
    const last = this.dispatch();
    if (last) out.push(last);
    return out;
  }

  private nextLineBreak(): number {
    const lf = this.buffer.indexOf("\n");
    const cr = this.buffer.indexOf("\r");
    // A lone "\r" at the very end may be the first half of "\r\n": wait for more input.
    if (cr !== -1 && cr === this.buffer.length - 1 && (lf === -1 || lf > cr)) return lf;
    if (lf === -1) return cr;
    if (cr === -1) return lf;
    return Math.min(lf, cr);
  }

  private processLine(line: string): RawSseEvent | null {
    if (line === "") return this.dispatch();
    if (line.startsWith(":")) return null; // comment / keep-alive
    const colon = line.indexOf(":");
    const field = colon === -1 ? line : line.slice(0, colon);
    let value = colon === -1 ? "" : line.slice(colon + 1);
    if (value.startsWith(" ")) value = value.slice(1);
    if (field === "event") this.eventName = value;
    else if (field === "data") this.dataLines.push(value);
    return null;
  }

  private dispatch(): RawSseEvent | null {
    if (this.dataLines.length === 0) {
      this.eventName = "";
      return null;
    }
    const event = { event: this.eventName || "message", data: this.dataLines.join("\n") };
    this.eventName = "";
    this.dataLines = [];
    return event;
  }
}
