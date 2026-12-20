"""Shared search-path validation and normalization utilities for AsciiDoctype."""

from __future__ import annotations

import os
from collections.abc import Sequence
from pathlib import Path

__all__ = ["normalize_search_paths"]


def normalize_search_paths(
    search_paths: Sequence[str | os.PathLike[str]] | None,
    *,
    param_name: str = "search_paths",
) -> list[Path]:
    """Validate and deduplicate a sequence of directory paths (rejecting bare str/bytes/Path)."""
    if search_paths is None:
        return []
    if isinstance(search_paths, (str, bytes, os.PathLike)):
        raise TypeError(
            f"{param_name} must be a sequence of path-like objects, "
            f"not {type(search_paths).__name__}."
        )
    deduped: list[Path] = []
    seen: set[Path] = set()
    for p in search_paths:
        resolved = Path(p).resolve()
        if resolved not in seen:
            seen.add(resolved)
            deduped.append(resolved)
    return deduped
