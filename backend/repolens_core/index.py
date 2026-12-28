"""Index a single workspace and reuse vectors by content and model identity."""

import json
import sqlite3
from pathlib import Path
from time import perf_counter

from .retrieval import CharacterVectors, HybridIndex, MiniLM
from .source import MAX_FILES, MAX_SOURCE_BYTES, Chunk, digest, parse, paths, prioritized, read_source

MAX_CHUNKS = 12_000


class WorkspaceIndex:
    def __init__(self, root: Path, cache: Path | None, embedder: CharacterVectors | MiniLM):
        self.root = root.resolve(strict=True)
        if not self.root.is_dir():
            raise ValueError("Choose a workspace folder.")
        self.embedder = embedder
        if cache is not None:
            cache.mkdir(parents=True, exist_ok=True)
        workspace = digest(str(self.root).encode("utf-8"))
        database = str(cache / f"{workspace}.sqlite3") if cache is not None else ":memory:"
        self.db = sqlite3.connect(database)
        self.db.execute("CREATE TABLE IF NOT EXISTS vectors (key TEXT PRIMARY KEY, data TEXT NOT NULL)")
        self.files: dict[str, tuple[str, list[Chunk]]] = {}
        self.snapshot = None
        self.index = HybridIndex([], [], embedder)

    def close(self):
        self.db.close()

    def refresh(self) -> dict:
        started = perf_counter()
        previous = self.files
        next_files = {}
        skipped = 0
        chunk_count = 0
        bytes_read = 0
        limited = False

        for position, path in enumerate(prioritized(list(paths(self.root)))):
            if position >= MAX_FILES or bytes_read >= MAX_SOURCE_BYTES:
                limited = True
                break
            data = read_source(self.root, path)
            if data is None:
                skipped += 1
                continue
            bytes_read += len(data)
            revision = digest(data)
            old = self.files.get(path)
            try:
                chunks = old[1] if old and old[0] == revision else parse(path, data, revision)
            except (UnicodeError, SyntaxError, LookupError):
                skipped += 1
                continue
            chunk_count += len(chunks)
            if chunk_count > MAX_CHUNKS:
                limited = True
                break
            next_files[path] = (revision, chunks)

        next_files = dict(sorted(next_files.items()))
        snapshot = digest(json.dumps(
            [(path, record[0]) for path, record in next_files.items()], ensure_ascii=True
        ).encode())
        reused = len(self.index.chunks)
        embedded = 0
        if snapshot != self.snapshot:
            chunks = [chunk for _, group in next_files.values() for chunk in group]
            vectors, reused, embedded = self._vectors(chunks)
            self.index = HybridIndex(chunks, vectors, self.embedder)
            self.files = next_files
            self.snapshot = snapshot

        return {
            "files": len(next_files), "chunks": len(self.index.chunks), "skipped": skipped,
            "added": len(next_files.keys() - previous.keys()),
            "changed": sum(previous[path][0] != entry[0] for path, entry in next_files.items() if path in previous),
            "removed": len(previous.keys() - next_files.keys()),
            "reused": reused, "embedded": embedded, "limited": limited, "snapshot": snapshot[:12],
            "indexMs": round((perf_counter() - started) * 1000, 2), "vectorizer": self.embedder.name,
        }

    def _vectors(self, chunks: list[Chunk]):
        by_key = {digest(f"{self.embedder.name}\n{chunk.search_text}".encode()): chunk.search_text
                  for chunk in chunks}
        values = {}
        new = {}
        # Keep SQL argument counts bounded across packaged SQLite versions.
        keys = list(by_key)
        for offset in range(0, len(keys), 500):
            batch = keys[offset:offset + 500]
            placeholders = ",".join("?" for _ in batch)
            for key, value in self.db.execute(f"SELECT key, data FROM vectors WHERE key IN ({placeholders})", batch):
                values[key] = json.loads(value)
        for key in by_key.keys() - values.keys():
            new[key] = by_key[key]
        ordered = sorted(new)
        for offset in range(0, len(ordered), 64):
            batch = ordered[offset:offset + 64]
            vectors = self.embedder.encode([new[key] for key in batch])
            values.update(zip(batch, vectors, strict=True))
        with self.db:
            self.db.execute("CREATE TEMP TABLE IF NOT EXISTS active (key TEXT PRIMARY KEY)")
            self.db.execute("DELETE FROM active")
            self.db.executemany("INSERT INTO active VALUES (?)", ((key,) for key in keys))
            self.db.execute("DELETE FROM vectors WHERE key NOT IN (SELECT key FROM active)")
            self.db.executemany("INSERT OR REPLACE INTO vectors VALUES (?, ?)",
                                ((key, json.dumps(values[key])) for key in ordered))
        result = [values[digest(f"{self.embedder.name}\n{chunk.search_text}".encode())] for chunk in chunks]
        return result, len(chunks) - len(new), len(new)
