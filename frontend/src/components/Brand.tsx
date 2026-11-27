export function Brand({ tone = "dark" }: { tone?: "dark" | "light" }) {
  const fill = tone === "dark" ? "#f4f6f2" : "#1d3b33";
  const line = tone === "dark" ? "#1d3b33" : "#f4f6f2";
  return (
    <div className="flex items-center gap-2.5">
      <svg viewBox="0 0 32 32" className="size-7" aria-hidden>
        <path d="M8 4h11l6 6v18H8z" fill={fill} />
        <path d="M19 4v6h6" fill="none" stroke={line} strokeWidth="1.4" strokeLinejoin="round" />
        <rect x="10.5" y="14" width="12" height="4" rx="1" fill="#f3d64a" />
        <path d="M11 22h8M11 10h5" stroke={line} strokeWidth="1.8" strokeLinecap="round" />
      </svg>
      <span
        className={
          tone === "dark"
            ? "font-serif text-lg font-semibold tracking-[-0.01em] text-sheet"
            : "font-serif text-lg font-semibold tracking-[-0.01em] text-ink"
        }
      >
        DocuMind
      </span>
    </div>
  );
}
