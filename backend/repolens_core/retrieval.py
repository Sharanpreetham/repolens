"""BM25, local vector similarity, and reciprocal rank fusion."""

import hashlib
import math
import os
import re
from collections import Counter, defaultdict
from pathlib import Path

from .source import Chunk

STOP = frozenset("""
a an and any are as at be by can code could do does for from get has have how i in is it
its me of on or please repo repository show tell that the their there these this to use
was what when where which who will with would you
""".split())


def words(text: str) -> list[str]:
    tokens = []
    for word in re.findall(r"[a-zA-Z0-9_]+", text):
        parts = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", word)
        tokens.append(word.lower())
        if "_" in word or " " in parts:
            tokens.extend(parts.replace("_", " ").lower().split())
    return tokens


class CharacterVectors:
    # Sparse character trigram vectors are deterministic and require no model download.
    name = "character-trigrams-v1"
    threshold = 0.24

    def encode(self, texts: list[str]) -> list[dict[str, float]]:
        vectors = []
        for text in texts:
            grams: Counter[str] = Counter()
            for word in words(text):
                if word in STOP or len(word) < 2:
                    continue
                padded = f"^{word}$"
                grams.update(padded[i:i + 3] for i in range(len(padded) - 2))
            weights = {gram: 1 + math.log(count) for gram, count in grams.items()}
            norm = math.sqrt(sum(weight * weight for weight in weights.values())) or 1
            vectors.append({gram: weight / norm for gram, weight in weights.items()})
        return vectors

    @staticmethod
    def similarity(left: dict[str, float], right: dict[str, float]) -> float:
        return sum(weight * right.get(gram, 0) for gram, weight in left.items())


class MiniLM:
    threshold = 0.48  # Provisional. Evaluate against the labeled set before tuning.

    def __init__(self, directory: Path | None = None):
        os.environ["HF_HUB_OFFLINE"] = "1"
        from huggingface_hub import snapshot_download
        from sentence_transformers import SentenceTransformer

        location = directory or Path(snapshot_download(
            "sentence-transformers/all-MiniLM-L6-v2", local_files_only=True,
        ))
        from .source import digest

        # Derive cache identity from the actual model files, including local models.
        hashes = []
        for file in sorted(location.rglob("*")):
            if file.is_file():
                with file.open("rb") as handle:
                    checksum = hashlib.file_digest(handle, "sha256").hexdigest()
                    hashes.append((file.relative_to(location).as_posix(), checksum))
        self.name = "minilm:" + digest(repr(hashes).encode())[:20]
        self.model = SentenceTransformer(
            str(location), local_files_only=True, trust_remote_code=False,
            model_kwargs={"use_safetensors": True},
        )

    def encode(self, texts: list[str]) -> list[list[float]]:
        return self.model.encode(texts, normalize_embeddings=True, show_progress_bar=False).tolist()

    @staticmethod
    def similarity(left: list[float], right: list[float]) -> float:
        return sum(a * b for a, b in zip(left, right, strict=True))


class HybridIndex:
    def __init__(self, chunks: list[Chunk], vectors: list, embedder: CharacterVectors | MiniLM):
        self.chunks = chunks
        self.vectors = vectors
        self.embedder = embedder
        self.postings = defaultdict(list)
        self.lengths = []
        for index, chunk in enumerate(chunks):
            # Symbols and paths should carry extra weight for exact lookups.
            tokens = words(f"{chunk.path}\n{chunk.symbol}\n{chunk.symbol}\n{chunk.text}")
            self.lengths.append(len(tokens))
            for term, frequency in Counter(tokens).items():
                self.postings[term].append((index, frequency))
        self.average = sum(self.lengths) / len(chunks) if chunks else 1

    def search(self, query: str, limit: int, strategy: str = "hybrid") -> list[dict]:
        terms = set(words(query)) - STOP
        if not terms or not self.chunks:
            return []
        lexical = defaultdict(float)
        if strategy != "vector":
            for term in sorted(terms):
                posting = self.postings.get(term, ())
                idf = math.log1p((len(self.chunks) - len(posting) + .5) / (len(posting) + .5))
                for index, frequency in posting:
                    norm = 1.5 * (.25 + .75 * self.lengths[index] / max(self.average, 1))
                    lexical[index] += idf * frequency * 2.5 / (frequency + norm)
        vector = {}
        if strategy != "bm25":
            query_vector = self.embedder.encode([query])[0]
            for index, candidate in enumerate(self.vectors):
                similarity = self.embedder.similarity(query_vector, candidate)
                if similarity >= self.embedder.threshold or (index in lexical and similarity > 0):
                    vector[index] = similarity
        rankings = []
        for scores in (lexical, vector):
            ordered = sorted(scores, key=lambda index: (-scores[index], self.chunks[index].id))
            rankings.append({index: rank for rank, index in enumerate(ordered[:max(limit * 4, 20)], 1)})
        lexical_rank, vector_rank = rankings
        fused = defaultdict(float)
        for ranks in rankings:
            for index, rank in ranks.items():
                fused[index] += 1 / (60 + rank)
        ordered = sorted(fused, key=lambda index: (-fused[index], self.chunks[index].id))[:limit]
        matches = []
        for index in ordered:
            chunk = self.chunks[index]
            matches.append({
                "id": f"S{len(matches) + 1}", "path": chunk.path, "symbol": chunk.symbol,
                "start": chunk.start, "end": chunk.end, "text": chunk.text, "revision": chunk.revision,
                "matchedTerms": sorted(terms.intersection(words(chunk.search_text))),
                "lexicalRank": lexical_rank.get(index), "vectorRank": vector_rank.get(index),
                "similarity": round(vector[index], 3) if index in vector else None,
                "rankScore": round(fused[index], 6),
            })
        return matches
