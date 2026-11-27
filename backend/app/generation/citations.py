import re

from app.generation.prompts import NOT_FOUND_ANSWER

_CITATION = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")


def extract_citations(answer: str, max_index: int) -> list[int]:
    """Cited excerpt numbers in order of first appearance; out-of-range numbers are ignored."""
    seen: list[int] = []
    for match in _CITATION.finditer(answer):
        for part in match.group(1).split(","):
            n = int(part)
            if 1 <= n <= max_index and n not in seen:
                seen.append(n)
    return seen


def is_not_found(answer: str) -> bool:
    return answer.strip().lower().startswith(NOT_FOUND_ANSWER.lower().rstrip("."))
