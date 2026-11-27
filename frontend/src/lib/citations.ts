// Same pattern as backend/app/generation/citations.py: [1], [1][3], [1, 3]
const CITATION = /\[(\d+(?:\s*,\s*\d+)*)\](?!\()/g;
const CODE = /(```[\s\S]*?(?:```|$)|`[^`\n]*`)/g;

export const CITE_PREFIX = "#cite-";

/**
 * Rewrites citation markers into markdown links (`[2](#cite-2)`) so the renderer can turn
 * them into interactive markers. Numbers that don't match a known source stay as plain text,
 * and code spans are left untouched.
 */
export function linkifyCitations(text: string, valid: ReadonlySet<number>): string {
  return text
    .split(CODE)
    .map((part, i) => {
      if (i % 2 === 1) return part; // a code span or block
      return part.replace(CITATION, (whole, nums: string) => {
        const numbers = nums.split(",").map((n) => Number.parseInt(n.trim(), 10));
        if (!numbers.every((n) => valid.has(n))) return whole;
        return numbers.map((n) => `[${n}](${CITE_PREFIX}${n})`).join("");
      });
    })
    .join("");
}

export function citationFromHref(href: string | undefined): number | null {
  if (!href?.startsWith(CITE_PREFIX)) return null;
  const n = Number.parseInt(href.slice(CITE_PREFIX.length), 10);
  return Number.isFinite(n) ? n : null;
}
