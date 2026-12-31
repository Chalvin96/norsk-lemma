import json
from pathlib import Path
from threading import RLock

from norsk_lexicon.formats.json import canonical
from norsk_lexicon.workspace.atomic import file_lock, write_text_atomically

K_RESULT_LOCK = RLock()


def write_json(path, value):
    write_text_atomically(path, canonical(value) + "\n")


def hold_run_lock(journal):
    return file_lock(
        Path(journal) / "generate.lock",
        nonblocking=True,
        error_prefix="another generate run holds",
    )


def next_sequence(directory):
    sequences = []
    for path in directory.glob("*.json"):
        try:
            sequence = json.loads(path.read_text())["sequence"]
            if type(sequence) is not int:
                raise ValueError("sequence must be an integer")
            sequences.append(sequence)
        except (ValueError, TypeError, KeyError) as exc:
            raise ValueError(f"invalid saved result {path}: {exc}") from exc
    return 1 + max(sequences, default=0)
