import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { DocumentInfo } from "../../types/api";
import { DocumentRow } from "./DocumentRow";

function doc(patch: Partial<DocumentInfo> = {}): DocumentInfo {
  return {
    id: "d1",
    filename: "handbook.pdf",
    file_type: "pdf",
    size_bytes: 120_000,
    page_count: 50,
    char_count: 150_000,
    created_at: "2026-11-27T10:00:00Z",
    chunk_count: 245,
    chunking: null,
    status: "ready",
    progress: 1,
    error: null,
    queue_position: 0,
    ...patch,
  };
}

function row(d: DocumentInfo, onDelete = vi.fn()) {
  render(
    <ul>
      <DocumentRow doc={d} included deleting={false} onToggle={() => {}} onDelete={onDelete} />
    </ul>,
  );
  return onDelete;
}

describe("DocumentRow", () => {
  it("shows page and passage counts for a ready document", () => {
    row(doc());
    expect(screen.getByText("50 pages, 245 passages, 117 KB")).toBeInTheDocument();
    expect(screen.getByRole("checkbox", { name: "Use handbook.pdf in answers" })).toBeInTheDocument();
  });

  it("shows indexing progress and lets the user stop it", async () => {
    const user = userEvent.setup();
    const onDelete = row(doc({ status: "indexing", progress: 0.42 }));
    expect(screen.getByText("Indexing 42% of 245 passages")).toBeInTheDocument();
    expect(screen.getByRole("progressbar", { name: "Indexing handbook.pdf" })).toHaveAttribute(
      "aria-valuenow",
      "42",
    );
    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Stop indexing handbook.pdf" }));
    expect(onDelete).toHaveBeenCalled();
  });

  it("says the file is being read before passages are known", () => {
    row(doc({ status: "indexing", progress: 0, chunk_count: 0, page_count: 0 }));
    expect(screen.getByText("Reading the file")).toBeInTheDocument();
    expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();
  });

  it("says when the document is waiting behind others", () => {
    row(doc({ status: "indexing", progress: 0, chunk_count: 0, queue_position: 2 }));
    expect(screen.getByText("Waiting for 2 other documents to finish")).toBeInTheDocument();
    expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();
  });

  it("explains a failure and offers removal", async () => {
    const user = userEvent.setup();
    const onDelete = row(doc({ status: "failed", error: "Indexing stopped because the server restarted." }));
    expect(screen.getByText("Indexing stopped because the server restarted.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Remove handbook.pdf" }));
    expect(onDelete).toHaveBeenCalled();
  });
});
