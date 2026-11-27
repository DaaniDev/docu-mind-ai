import { act, render, renderHook, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { type GeminiKeyApi, useGeminiKey } from "../../hooks/useGeminiKey";
import { GeminiKeyField } from "./GeminiKeyField";

const KEY = "AIzaSyUserOwnKey_0123456789abcdefghij";

function api(patch: Partial<GeminiKeyApi> = {}): GeminiKeyApi {
  return { key: null, remember: false, save: vi.fn(), clear: vi.fn(), ...patch };
}

describe("GeminiKeyField", () => {
  it("marks the key as required when the server has none, and rejects malformed keys", async () => {
    const user = userEvent.setup();
    const gemini = api();
    render(<GeminiKeyField gemini={gemini} serverHasKey={false} check={{ status: "idle" }} onRetryCheck={() => {}} />);
    expect(screen.getByText("Required")).toBeInTheDocument();
    await user.type(screen.getByLabelText("Your Gemini API key"), "not a key");
    await user.click(screen.getByRole("button", { name: "Use this key" }));
    expect(screen.getByRole("alert")).toHaveTextContent("doesn't look like a Gemini API key");
    expect(gemini.save).not.toHaveBeenCalled();
  });

  it("accepts the newer AQ. auth keys", async () => {
    const user = userEvent.setup();
    const gemini = api();
    render(<GeminiKeyField gemini={gemini} serverHasKey={false} check={{ status: "idle" }} onRetryCheck={() => {}} />);
    const aqKey = "AQ.Ab8RN6JywhTw4HqaKz_example-auth-key-0123456789abcd";
    await user.type(screen.getByLabelText("Your Gemini API key"), aqKey);
    await user.click(screen.getByRole("button", { name: "Use this key" }));
    expect(gemini.save).toHaveBeenCalledWith(aqKey, false);
  });

  it("saves a valid key for this tab, or on the device when asked", async () => {
    const user = userEvent.setup();
    const gemini = api();
    render(<GeminiKeyField gemini={gemini} serverHasKey check={{ status: "idle" }} onRetryCheck={() => {}} />);
    expect(screen.getByText("Optional")).toBeInTheDocument();
    const input = screen.getByLabelText("Your Gemini API key");
    expect(input).toHaveAttribute("type", "password");
    await user.click(screen.getByRole("button", { name: "Show key" }));
    expect(input).toHaveAttribute("type", "text");

    await user.type(input, `  ${KEY} `);
    await user.click(screen.getByRole("checkbox", { name: "Remember on this device" }));
    await user.click(screen.getByRole("button", { name: "Use this key" }));
    expect(gemini.save).toHaveBeenCalledWith(KEY, true);
  });

  it("shows only the last four characters of a saved key and whether it works", async () => {
    const user = userEvent.setup();
    const gemini = api({ key: KEY });
    const { rerender } = render(
      <GeminiKeyField
        gemini={gemini}
        serverHasKey={false}
        check={{ status: "ready", models: ["a", "b", "c"], defaultModel: "a" }}
        onRetryCheck={() => {}}
      />,
    );
    expect(screen.getByText("Key ending in ghij")).toBeInTheDocument();
    expect(screen.queryByDisplayValue(KEY)).not.toBeInTheDocument();
    expect(screen.getByText("Your key works. 3 models available.")).toBeInTheDocument();

    rerender(
      <GeminiKeyField
        gemini={gemini}
        serverHasKey={false}
        check={{ status: "error", message: "Gemini rejected the API key or denied access." }}
        onRetryCheck={() => {}}
      />,
    );
    expect(screen.getByRole("alert")).toHaveTextContent("Gemini rejected the API key");
    await user.click(screen.getByRole("button", { name: "Remove" }));
    expect(gemini.clear).toHaveBeenCalled();
  });
});

describe("useGeminiKey", () => {
  it("keeps the key in sessionStorage unless the user asks to remember it", () => {
    const { result } = renderHook(() => useGeminiKey());
    act(() => result.current.save(KEY, false));
    expect(window.sessionStorage.getItem("documind.geminiKey")).toBe(KEY);
    expect(window.localStorage.getItem("documind.geminiKey")).toBeNull();

    act(() => result.current.save(KEY, true));
    expect(window.localStorage.getItem("documind.geminiKey")).toBe(KEY);
    expect(window.sessionStorage.getItem("documind.geminiKey")).toBeNull();

    act(() => result.current.clear());
    expect(result.current.key).toBeNull();
    expect(window.localStorage.getItem("documind.geminiKey")).toBeNull();
  });

  it("restores a remembered key on the next visit", () => {
    window.localStorage.setItem("documind.geminiKey", KEY);
    const { result } = renderHook(() => useGeminiKey());
    expect(result.current).toMatchObject({ key: KEY, remember: true });
  });
});
