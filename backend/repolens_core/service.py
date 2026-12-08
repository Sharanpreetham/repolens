"""Shared application layer for the VS Code worker, CLI, and evaluation."""

from time import perf_counter

from .answers import Ollama, context_for, evidence
from .index import WorkspaceIndex
from .retrieval import MiniLM

MAX_QUERY = 2000


class RepoLens:
    def __init__(self, index: WorkspaceIndex, model: str | None = None):
        self.workspace = index
        self.generator = Ollama(model) if model else None

    def refresh(self) -> dict:
        state = self.workspace.refresh()
        state["model"] = self.generator.model if self.generator else None
        state["modelStatus"] = self.generator.readiness() if self.generator else "evidence mode"
        return state

    def query(self, text: str, emit, strategy: str = "hybrid", limit: int = 5) -> dict:
        if not isinstance(text, str) or not 1 <= len(text.strip()) <= MAX_QUERY:
            raise ValueError(f"Enter a question between 1 and {MAX_QUERY} characters.")
        if strategy not in {"hybrid", "bm25", "vector"}:
            raise ValueError("Choose a valid retrieval strategy.")
        if type(limit) is not int or not 1 <= limit <= 10:
            raise ValueError("Choose between 1 and 10 sources.")
        emit("phase", {"label": "Checking saved files…"})
        state = self.workspace.refresh()
        emit("index", state)
        started = perf_counter()
        matches = self.workspace.index.search(text, limit, strategy)
        context = context_for(matches)
        context_ids = {source["id"] for source in context}
        for match in matches:
            match["inContext"] = match["id"] in context_ids
        retrieval_ms = round((perf_counter() - started) * 1000, 2)
        emit("sources", {"matches": matches, "retrievalMs": retrieval_ms})
        embedder = self.workspace.embedder
        threshold = embedder.threshold if strategy != "bm25" and isinstance(embedder, MiniLM) else None
        result = evidence(text, matches, threshold)
        notice = None
        generation_ms = None
        if self.generator and result["status"] != "insufficient" and context:
            emit("phase", {"label": f"Checking citations from {self.generator.model}…"})
            started = perf_counter()
            try:
                result = self.generator.generate(text, context, lambda label: emit("phase", {"label": label}))
            except (OSError, ValueError, AttributeError, TypeError):
                notice = "The local model did not return a usable answer. Showing source excerpts."
            generation_ms = round((perf_counter() - started) * 1000, 2)
        return {**result, "notice": notice, "generationMs": generation_ms, "retrievalMs": retrieval_ms}
