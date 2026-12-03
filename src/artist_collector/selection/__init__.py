from __future__ import annotations


def parse_selection(spec: str, count: int) -> list[int]:
    """Parse a selection like '1,3,5-8' into 0-based indices."""
    picked: set[int] = set()
    for raw_part in spec.split(","):
        part = raw_part.strip()
        if not part:
            continue
        if "-" in part:
            start_text, end_text = part.split("-", 1)
            start, end = int(start_text), int(end_text)
        else:
            start = end = int(part)
        if start < 1 or end > count or start > end:
            raise ValueError(f"Selection item {part!r} is outside 1..{count}.")
        picked.update(range(start - 1, end))
    if not picked:
        raise ValueError("Empty selection.")
    return sorted(picked)
