import { describe, expect, it } from "vitest";
import { citationFromHref, linkifyCitations } from "./citations";

const valid = new Set([1, 2, 3]);

describe("linkifyCitations", () => {
  it("links single, adjacent and comma-separated markers", () => {
    expect(linkifyCitations("A [1]. B [1][3]. C [2, 3].", valid)).toBe(
      "A [1](#cite-1). B [1](#cite-1)[3](#cite-3). C [2](#cite-2)[3](#cite-3).",
    );
  });

  it("leaves numbers without a matching source as plain text", () => {
    expect(linkifyCitations("See [7] and [1, 9].", valid)).toBe("See [7] and [1, 9].");
  });

  it("does not touch code spans, code blocks or existing links", () => {
    const text = "Use `arr[1]` here.\n\n```\nx = y[2]\n```\n\n[1](https://example.com) and [2]";
    expect(linkifyCitations(text, valid)).toBe(
      "Use `arr[1]` here.\n\n```\nx = y[2]\n```\n\n[1](https://example.com) and [2](#cite-2)",
    );
  });

  it("handles an unterminated code block while streaming", () => {
    expect(linkifyCitations("Fact [1].\n```\ncode [2]", valid)).toBe("Fact [1](#cite-1).\n```\ncode [2]");
  });
});

describe("citationFromHref", () => {
  it("parses citation anchors only", () => {
    expect(citationFromHref("#cite-4")).toBe(4);
    expect(citationFromHref("https://example.com")).toBeNull();
    expect(citationFromHref(undefined)).toBeNull();
  });
});
