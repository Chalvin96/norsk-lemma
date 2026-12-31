from collections import deque
from collections.abc import Callable, Iterable, Iterator, Sized
from concurrent.futures import ProcessPoolExecutor
from itertools import islice

from tqdm import tqdm

from norsk_lexicon.workspace.settings import K_DEFAULT_WORKERS


def _process_chunk(function, chunk):
    return [function(item) for item in chunk]


def map_articles[K, V](
    function: Callable[[K], V],
    entries: Iterable[K],
    *,
    workers: int = K_DEFAULT_WORKERS,
    desc: str,
    initializer=None,
    initargs=(),
    chunksize: int = 32,
) -> Iterator[V]:
    if workers < 1:
        raise ValueError("workers must be greater than zero")
    total = len(entries) if isinstance(entries, Sized) else None
    if workers == 1 or total in (0, 1):
        yield from tqdm(map(function, entries), total=total, unit="article", desc=desc)
        return
    max_in_flight = workers * 4
    pending = iter(entries)
    with ProcessPoolExecutor(
        max_workers=workers, initializer=initializer, initargs=initargs
    ) as pool:
        in_flight: deque = deque()

        def submit_next() -> bool:
            chunk = list(islice(pending, chunksize))
            if not chunk:
                return False
            in_flight.append(pool.submit(_process_chunk, function, chunk))
            return True

        for _ in range(max_in_flight):
            if not submit_next():
                break
        with tqdm(total=total, unit="article", desc=desc) as progress:
            while in_flight:
                future = in_flight.popleft()
                submit_next()
                for result in future.result():
                    progress.update()
                    yield result
