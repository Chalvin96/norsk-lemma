"""Shared diagnostics for source markup that must block an article."""

from dataclasses import dataclass


class SourceMarkupError(ValueError):
    """Source markup or its concept catalog cannot be trusted."""


@dataclass(frozen=True)
class SourcePath:
    article_id: int | None
    path: str

    def describe(self, message: str) -> str:
        prefix = ""
        if self.article_id is not None:
            prefix += f"article {self.article_id} "
        if self.path:
            prefix += f"path {self.path} "
        return f"{prefix}{message}"
