from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class AudioJob:
    key: tuple[str, str | None, int | None]
    text: str
    provider: str
    voice: str
    language_code: str
    filename: str
    article_ids: list[int] = field(default_factory=list)
    source_lemma_ids: list[int] = field(default_factory=list)
    pronunciation_source: str | None = None
    tone_status: str | None = None
    tone: int | None = None
    content_sha256: str | None = None

    @property
    def relative_path(self) -> str:
        return f"audio/lemma/{self.provider}/{self.voice}/{self.filename}"

    @property
    def public_url(self) -> str:
        return f"{K_AUDIO_BASE_URL}/{self.relative_path}"


K_AUDIO_BASE_URL = "https://media.umebocchi.com"
