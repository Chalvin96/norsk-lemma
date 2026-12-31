from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from norsk_lexicon.workspace.atomic import write_text_atomically


def write_lemma(lemma_dir: Path, article_id: int, data: dict[str, Any]) -> Path:
    lemma_dir.mkdir(parents=True, exist_ok=True)
    output_path = lemma_dir / f"{article_id}.json"
    # Trailing newline matches the committed export and the frequency stage's
    # writer, so export -> frequency doesn't rewrite every file just for a newline.
    write_text_atomically(
        output_path, json.dumps(data, ensure_ascii=False, indent=2) + "\n", sync=False
    )
    return output_path


def write_article(articles_dir: Path, article_id: int, data: dict[str, Any]) -> None:
    output_path = articles_dir / f"{article_id}.json"
    write_text_atomically(output_path, json.dumps(data, ensure_ascii=False))
