"""BM25, local vector similarity, and reciprocal rank fusion."""

import hashlib
import math
import os
import re
from array import array
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

from .source import Chunk

STOP = frozenset("""
a an and any are as at be by can code could do does for from get has have how i in is it
its me of on or please repo repository show tell that the their there these this to use
was what when where which who will with would you
""".split())


@lru_cache(maxsize=100_000)
def _parts(word: str) -> tuple[str, ...]:
    """Split one identifier, keeping the whole name as the first part."""
    parts = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", word)
    if "_" in word or " " in parts:
        return (word.lower(), *parts.replace("_", " ").lower().split())
    return (word.lower(),)


def words(text: str) -> list[str]:
    return [part for word in re.findall(r"[a-zA-Z0-9_]+", text) for part in _parts(word)]


SUFFIXES = (
    ("ies", "y"), ("ations", "at"), ("ation", "at"), ("ating", "at"), ("ated", "at"), ("ates", "at"), ("ate", "at"),
    ("ings", ""), ("ing", ""), ("ied", "y"), ("ers", "er"), ("ed", ""), ("es", ""), ("s", ""),
)


@lru_cache(maxsize=100_000)
def stem(word: str) -> str:
    """Reduce common English endings so "validates" finds "validation". Stems need not be real words."""
    if not word.endswith("ss"):
        for suffix, replacement in SUFFIXES:
            if word.endswith(suffix) and len(word) - len(suffix) >= 3:
                word = word[:-len(suffix)] + replacement
                break
    if len(word) > 4 and word[-1] == word[-2] and word[-1] not in "sl":
        word = word[:-1]
    return word[:-1] if len(word) > 4 and word.endswith("e") else word


def query_terms(text: str) -> dict[str, str]:
    """Map each stem in a question to the word the person typed."""
    terms = {}
    for word in words(text):
        if word not in STOP:
            terms.setdefault(stem(word), word)
    return terms


# With BM25 alone there is no similarity, so the matched share of the question decides.
LEXICAL_FLOOR = 0.2
COVERAGE_WEIGHT = 0.5


def supported(matches: list[dict], floor: float | None) -> bool:
    """Decide whether any result is close enough to the question to present as evidence."""
    if floor is None:
        return any(match["coverage"] >= LEXICAL_FLOOR for match in matches)
    return any((match["similarity"] or 0) + COVERAGE_WEIGHT * match["coverage"] >= floor for match in matches)


class CharacterVectors:
    # Sparse character trigram vectors are deterministic and require no model download.
    name = "character-trigrams-v1"
    threshold = 0.24
    # A result must reach this similarity + COVERAGE_WEIGHT * coverage to count as evidence.
    # Set on the tuning packages and the authored questions. A higher floor refuses more unrelated
    # questions, but also refuses too many short ones that the source does answer.
    evidence_floor = 0.40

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
    def scorer(vectors: list[dict[str, float]]):
        """Invert the sparse vectors so a query only visits chunks that share a trigram."""
        postings = defaultdict(lambda: (array("l"), array("f")))
        for index, vector in enumerate(vectors):
            for gram, weight in vector.items():
                ids, weights = postings[gram]
                ids.append(index)
                weights.append(weight)

        def score(query: dict[str, float]) -> dict[int, float]:
            scores = defaultdict(float)
            for gram, weight in query.items():
                if gram in postings:
                    for index, other in zip(*postings[gram], strict=True):
                        scores[index] += weight * other
            return scores
        return score


class MiniLM:
    # Rank every chunk. A 0.48 cutoff here hid about half of the correct results on the tuning packages.
    threshold = 0.0
    evidence_floor = 0.46  # Chosen the same way as the character floor.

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
    def scorer(vectors: list[list[float]]):
        import numpy  # Installed with sentence-transformers.

        matrix = numpy.asarray(vectors, dtype="float32")
        return lambda query: dict(enumerate((matrix @ numpy.asarray(query, dtype="float32")).tolist()))


class HybridIndex:
    def __init__(self, chunks: list[Chunk], vectors: list, embedder: CharacterVectors | MiniLM):
        self.chunks = chunks
        self.embedder = embedder
        self.similarities = embedder.scorer(vectors) if chunks else None
        self.postings = defaultdict(list)
        self.lengths = []
        for index, chunk in enumerate(chunks):
            # Symbols and paths should carry extra weight for exact lookups.
            tokens = [stem(word) for word in words(f"{chunk.path}\n{chunk.symbol}\n{chunk.symbol}\n{chunk.text}")]
            self.lengths.append(len(tokens))
            for term, frequency in Counter(tokens).items():
                self.postings[term].append((index, frequency))
        self.average = sum(self.lengths) / len(chunks) if chunks else 1

    def search(self, query: str, limit: int, strategy: str = "hybrid") -> list[dict]:
        terms = query_terms(query)
        if not terms or not self.chunks:
            return []
        weights = {}
        for term in sorted(terms):
            count = len(self.postings.get(term, ()))
            weights[term] = math.log1p((len(self.chunks) - count + .5) / (count + .5))
        total = sum(weights.values())
        lexical = defaultdict(float)
        if strategy != "vector":
            for term, idf in weights.items():
                for index, frequency in self.postings.get(term, ()):
                    norm = 1.5 * (.25 + .75 * self.lengths[index] / max(self.average, 1))
                    lexical[index] += idf * frequency * 2.5 / (frequency + norm)
        vector = {}
        if strategy != "bm25":
            for index, similarity in self.similarities(self.embedder.encode([query])[0]).items():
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
        matches = []
        seen = set()
        for index in sorted(fused, key=lambda index: (-fused[index], self.chunks[index].id)):
            chunk = self.chunks[index]
            # Long symbols span several chunks. Show the best one and leave room for other symbols.
            if not chunk.symbol.startswith("<"):
                if (chunk.path, chunk.symbol) in seen:
                    continue
                seen.add((chunk.path, chunk.symbol))
            if len(matches) == limit:
                break
            found = {stem(word) for word in words(chunk.search_text)}
            matches.append({
                "id": f"S{len(matches) + 1}", "path": chunk.path, "symbol": chunk.symbol,
                "start": chunk.start, "end": chunk.end, "text": chunk.text, "revision": chunk.revision,
                "matchedTerms": sorted(word for term, word in terms.items() if term in found),
                # The matched share of the question, where rare words count for more.
                "coverage": round(sum(weights[term] for term in terms if term in found) / total, 3),
                "lexicalRank": lexical_rank.get(index), "vectorRank": vector_rank.get(index),
                "similarity": round(vector[index], 3) if index in vector else None,
                "rankScore": round(fused[index], 6),
            })
        return matches
