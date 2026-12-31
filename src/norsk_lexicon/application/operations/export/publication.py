"""Project links to excluded targets as their supplied visible text."""

from copy import deepcopy


def remove_excluded_references(value, published):
    if isinstance(value, list):
        for child in value:
            remove_excluded_references(child, published)
        return
    if not isinstance(value, dict):
        return
    pointer_changed = value.get("role") == "pointer" and any(
        ref["article_id"] not in published for ref in value["content"]["references"]
    )
    if "text" in value and "segments" in value and "references" in value:
        original = value["references"]
        kept = [ref for ref in original if ref["article_id"] in published]
        indices = {index: kept.index(ref) for index, ref in enumerate(original) if ref in kept}

        def segments(rows):
            for row in rows:
                if row["type"] == "Reference":
                    index = row["reference_index"]
                    if index in indices:
                        row["reference_index"] = indices[index]
                    else:
                        row.clear()
                        row.update(type="Text", text=original[index]["anchor"]["text"])
                elif "segments" in row:
                    segments(row["segments"])

        segments(value["segments"])
        # English segments use the same source reference indices.
        for row in value.get("english_segments", []):
            if row["type"] == "Reference":
                remaining = [indices[i] for i in row["reference_indices"] if i in indices]
                if remaining:
                    row["reference_indices"] = remaining
                else:
                    row.pop("reference_indices")
                    row["type"] = "Text"
        value["references"] = kept
    if value.get("type") == "CompoundList":
        value["references"] = [
            ref
            if "article_id" not in ref or ref["article_id"] in published
            else deepcopy(ref["anchor"])
            for ref in value["references"]
        ]
    for child in value.values():
        remove_excluded_references(child, published)
    if pointer_changed:
        value.pop("pointer", None)
        value["role"] = "content"


_admission_published: frozenset[int] = frozenset()


def _init_admission_worker(published):
    global _admission_published
    _admission_published = published


def _validate_admission_chunk(chunk):
    import json

    published = _admission_published

    def walk(value, name):
        if isinstance(value, dict):
            identity = value.get("id")
            if isinstance(identity, dict) and identity.get("source") == "ordbokene":
                if identity["value"] not in published:
                    raise ValueError(f"excluded article {identity['value']} in {name}")
            if "article_id" in value and value["article_id"] not in published:
                raise ValueError(f"excluded reference {value['article_id']} in {name}")
            for child in value.values():
                walk(child, name)
        elif isinstance(value, list):
            for child in value:
                walk(child, name)

    for name, path in chunk:
        walk(json.loads(path.read_bytes()), name)


def validate_admission(files, published, *, workers=1):
    from concurrent.futures import ProcessPoolExecutor

    items = list(files.items())
    if workers > 1 and len(items) > 500:
        chunks = [items[i : i + 256] for i in range(0, len(items), 256)]
        with ProcessPoolExecutor(
            max_workers=workers, initializer=_init_admission_worker, initargs=(published,)
        ) as pool:
            for _ in pool.map(_validate_admission_chunk, chunks):
                pass
        return
    _init_admission_worker(published)
    _validate_admission_chunk(items)
