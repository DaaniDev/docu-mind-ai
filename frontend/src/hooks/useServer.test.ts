import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiClient, ApiError } from "../lib/api";
import type { ServerConfig } from "../types/api";
import { isWakeable, useServer } from "./useServer";

describe("isWakeable", () => {
  it("retries gateway errors and unreachable servers, not real errors", () => {
    expect(isWakeable(new ApiError(503, "unreachable", "asleep"))).toBe(true);
    expect(isWakeable(new ApiError(502, "unreachable", "x"))).toBe(true);
    expect(isWakeable(new ApiError(504, "unreachable", "x"))).toBe(true);
    expect(isWakeable(new ApiError(0, "network_error", "x"))).toBe(true);
    expect(isWakeable(new ApiError(500, "internal_error", "x"))).toBe(false);
    expect(isWakeable(new ApiError(422, "validation_failed", "x"))).toBe(false);
  });
});

describe("useServer", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("keeps trying while the server wakes up, then becomes ready", async () => {
    const client = new ApiClient({ sessionId: "session-aaaaaaaa" });
    const config = vi
      .spyOn(client, "config")
      .mockRejectedValueOnce(new ApiError(503, "unreachable", "asleep"))
      .mockRejectedValueOnce(new ApiError(0, "network_error", "starting"))
      .mockResolvedValue({ environment: "cloud" } as ServerConfig);

    const { result } = renderHook(() => useServer(client));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(result.current.state.status).toBe("waking");
    await act(async () => {
      await vi.advanceTimersByTimeAsync(6100);
    });
    expect(result.current.state.status).toBe("ready");
    expect(config).toHaveBeenCalledTimes(3);
  });

  it("reports a real error immediately instead of retrying", async () => {
    const client = new ApiClient({ sessionId: "session-aaaaaaaa" });
    vi.spyOn(client, "config").mockRejectedValue(new ApiError(500, "internal_error", "Broken config"));
    const { result } = renderHook(() => useServer(client));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(result.current.state).toEqual({ status: "error", message: "Broken config" });
  });
});
