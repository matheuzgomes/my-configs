"""Dryer's duplicate pairs that touch the changed lines, printed in dryer's text report.

Runs inside dryer's own environment (uvx --from <DRYER> python -I dryer_pairs.py) and reads one JSON
request on stdin: root, threshold, min_lines, spans, cache and pin. report(request) is the same run in-process,
so mutmut records which tests reach each function. A span is [relative_path, start, end]. Every
Python file under root is fingerprinted once per content and kept in the cache as 64-bit hashes; the files the
cache misses are fingerprinted in a process pool. Each form that overlaps a span is paired with every form, and
only the pairs the CLI would report are printed, in dryer's text format.
"""

import contextlib
import hashlib
import json
import math
import os
import struct
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import NamedTuple

from dryer.cli import Options
from dryer.model import Duplicate, Entry, Span
from dryer.report import format_text
from dryer.scan import _duplicate_key, scan_files
from dryer.shape import jaccard

FORMAT = 1
MAGIC = b"QGD1"
HEADER = len(MAGIC) + 1
FILES_PER_WORKER = 250
MAX_WORKERS = 8
ROW = struct.Struct("<iiiI")
MIN_NODES = Options(action="").min_nodes
UNKNOWN_CORES = 1
_stage = partial(tempfile.NamedTemporaryFile, delete=False)


@dataclass(frozen=True, slots=True)
class Form:
    file: str
    language: str
    start: int
    end: int
    nodes: int
    hashes: frozenset[int]


class Placed(NamedTuple):
    order: tuple[int, int]
    form: Form


@dataclass(frozen=True, slots=True)
class Source:
    path: Path
    name: str
    digest: str


class Store:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.unsaved: dict[str, bytes] = {}

    def read(self, digest: str) -> bytes | None:
        if digest in self.unsaved:
            return self.unsaved[digest]
        path = self.folder / digest
        try:
            data = path.read_bytes()
        except OSError:
            return None
        with contextlib.suppress(OSError):
            os.utime(path)
        return data

    def write(self, digest: str, data: bytes) -> None:
        try:
            with _stage(dir=self.folder) as handle:
                handle.write(data)
            os.replace(handle.name, self.folder / digest)
        except OSError:
            self.unsaved[digest] = data


@dataclass(frozen=True, slots=True)
class Run:
    root: Path
    spans: list[tuple[str, int, int]]
    threshold: float
    min_lines: int
    store: Store
    cores: int | None


def main() -> None:
    sys.stdout.write(report(json.loads(sys.stdin.read())))


def report(request: dict) -> str:
    min_lines = int(request["min_lines"])
    root = Path(request["root"]).resolve()
    run = Run(
        root=root,
        spans=[(name, int(start), int(end)) for name, start, end in request["spans"]],
        threshold=float(request["threshold"]),
        min_lines=min_lines,
        store=Store(_folder(Path(request["cache"]), key(str(request["pin"]), min_lines))),
        cores=os.process_cpu_count(),
    )
    sources = _sources(root)
    touched, missing = _known(run, sources)
    touched.extend(_refill(run, sources, missing))
    found = _stream(run, sources, touched)
    return format_text(sorted(found.values(), key=_duplicate_key))


def workers(missing: int, cores: int | None) -> int:
    return max(1, min((cores or UNKNOWN_CORES) - 1, math.ceil(missing / FILES_PER_WORKER), MAX_WORKERS))


def key(pin: str, min_lines: int) -> str:
    script = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    text = f"{pin}\0{min_lines}\0{MIN_NODES}\0{script}"
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def _folder(cache: Path, digest: str) -> Path:
    folder = cache / digest
    with contextlib.suppress(OSError):
        folder.mkdir(parents=True)
    return folder


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _python_files(root: Path) -> list[Path]:
    return sorted((path.resolve() for path in root.rglob("*.py") if path.is_file()), key=lambda path: path.as_posix())


def _sources(root: Path) -> list[Source]:
    return [Source(path, path.relative_to(root).as_posix(), _digest(path)) for path in _python_files(root)]


def _hash(fingerprint: str) -> int:
    return int.from_bytes(hashlib.blake2b(fingerprint.encode(), digest_size=8).digest(), "little", signed=True)


def _encode(entries: list[Entry]) -> bytes:
    language = entries[0].language.encode() if entries else b""
    parts: list[bytes] = [MAGIC, bytes([len(language)]), language]
    for entry in entries:
        hashes = sorted(_hash(text) for text in entry.fingerprints)
        parts.append(ROW.pack(entry.start_line, entry.end_line, entry.nodes, len(hashes)))
        parts.append(struct.pack(f"<{len(hashes)}q", *hashes))
    return b"".join(parts)


def _parse(data: bytes, name: str) -> list[Form]:
    if len(data) < HEADER or data[: len(MAGIC)] != MAGIC:
        raise ValueError("not a dryer cache entry")
    size = data[len(MAGIC)]
    if len(data) < HEADER + size:
        raise ValueError("short dryer cache entry")
    language = data[HEADER : HEADER + size].decode()
    position = HEADER + size
    forms: list[Form] = []
    for _ in range(len(data) // ROW.size):
        if position >= len(data):
            break
        start, end, nodes, count = ROW.unpack_from(data, position)
        position += ROW.size
        values: tuple[int, ...] = struct.unpack_from(f"<{count}q", data, position)
        position += 8 * count
        forms.append(Form(name, language, start, end, nodes, frozenset(values)))
    return forms


def _read_forms(store: Store, digest: str, name: str) -> list[Form] | None:
    data = store.read(digest)
    if data is None:
        return None
    try:
        return _parse(data, name)
    except (ValueError, struct.error):
        return None


def _scan(paths: list[Path], root: Path, min_lines: int) -> dict[str, list[Entry]]:
    entries, warnings = scan_files(paths, root, min_lines, MIN_NODES)
    for warning in warnings:
        sys.stderr.write(f"dryer: {warning}\n")
    grouped: dict[str, list[Entry]] = {}
    for entry in entries:
        grouped.setdefault(entry.file, []).append(entry)
    return grouped


def _store_batch(batch: list[tuple[Path, str]], root: Path, min_lines: int, folder: Path) -> dict[str, bytes]:
    store = Store(folder)
    grouped = _scan([path for path, _ in batch], root, min_lines)
    for path, digest in batch:
        store.write(digest, _encode(grouped.get(path.relative_to(root).as_posix(), [])))
    return store.unsaved


def _pooled(
    batches: list[list[tuple[Path, str]]], count: int, root: Path, min_lines: int, folder: Path
) -> list[dict[str, bytes]]:
    done: list[dict[str, bytes]] = []
    with contextlib.suppress(BrokenProcessPool), ProcessPoolExecutor(max_workers=count) as pool:
        for unsaved in pool.map(partial(_store_batch, root=root, min_lines=min_lines, folder=folder), batches):
            done.append(unsaved)
    return done


def _store_all(run: Run, missing: list[Source]) -> None:
    jobs: list[tuple[Path, str]] = [(source.path, source.digest) for source in missing]
    count = workers(len(jobs), run.cores)
    size = max(1, math.ceil(len(jobs) / count))
    batches: list[list[tuple[Path, str]]] = [jobs[start : start + size] for start in range(0, len(jobs), size)]
    done: list[dict[str, bytes]] = _pooled(batches, count, run.root, run.min_lines, run.store.folder) if count > 1 else []
    rest: list[dict[str, bytes]] = [
        _store_batch(batch, run.root, run.min_lines, run.store.folder) for batch in batches[len(done) :]
    ]
    for unsaved in [*done, *rest]:
        run.store.unsaved.update(unsaved)


def _known(run: Run, sources: list[Source]) -> tuple[list[Placed], list[int]]:
    touched: list[Placed] = []
    missing: list[int] = []
    for ordinal, source in enumerate(sources):
        forms = _read_forms(run.store, source.digest, source.name)
        if forms is None:
            missing.append(ordinal)
        else:
            touched.extend(_touching(ordinal, forms, run.spans))
    return touched, missing


def _refill(run: Run, sources: list[Source], missing: list[int]) -> list[Placed]:
    _store_all(run, [sources[ordinal] for ordinal in missing])
    touched: list[Placed] = []
    for ordinal in missing:
        source = sources[ordinal]
        forms: list[Form] = _read_forms(run.store, source.digest, source.name) or []
        touched.extend(_touching(ordinal, forms, run.spans))
    return touched


def _forms(run: Run, source: Source) -> list[Form]:
    forms = _read_forms(run.store, source.digest, source.name)
    if forms is not None:
        return forms
    data = _encode(_scan([source.path], run.root, run.min_lines).get(source.name, []))
    run.store.write(source.digest, data)
    return _parse(data, source.name)


def _stream(run: Run, sources: list[Source], touched: list[Placed]) -> dict[tuple, Duplicate]:
    found: dict[tuple, Duplicate] = {}
    for ordinal, source in enumerate(sources):
        for position, form in enumerate(_forms(run, source)):
            found.update(_matches(Placed((ordinal, position), form), touched, run.threshold))
    return found


def _matches(placed: Placed, touched: list[Placed], threshold: float) -> dict[tuple, Duplicate]:
    found: dict[tuple, Duplicate] = {}
    for other in touched:
        pair = _duplicate(other, placed, threshold)
        if pair is not None:
            found[_duplicate_key(pair)] = pair
    return found


def _touches(form: Form, spans: list[tuple[str, int, int]]) -> bool:
    return any(name == form.file and start <= form.end and form.start <= end for name, start, end in spans)


def _touching(ordinal: int, forms: list[Form], spans: list[tuple[str, int, int]]) -> list[Placed]:
    return [Placed((ordinal, position), form) for position, form in enumerate(forms) if _touches(form, spans)]


def _duplicate(first: Placed, second: Placed, threshold: float) -> Duplicate | None:
    if first.order == second.order:
        return None
    left, right = sorted((first, second))
    lf = left.form
    rf = right.form
    if lf.language != rf.language or (lf.file, lf.start, lf.end) == (rf.file, rf.start, rf.end):
        return None
    small, large = sorted((len(lf.hashes), len(rf.hashes)))
    if small < threshold * large:
        return None
    score = jaccard(lf.hashes, rf.hashes)
    if score < threshold:
        return None
    return Duplicate(
        score=score,
        language=lf.language,
        left=Span(lf.file, lf.start, lf.end),
        right=Span(rf.file, rf.start, rf.end),
        left_nodes=lf.nodes,
        right_nodes=rf.nodes,
    )


if __name__ == "__main__":
    main()
