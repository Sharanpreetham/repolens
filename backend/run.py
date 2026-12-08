"""Run the RepoLens CLI or its private line-delimited JSON worker."""

import argparse
import json
import sqlite3
import sys
from pathlib import Path

# The extension invokes Python in isolated mode, so only this trusted path is added.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from repolens_core.index import WorkspaceIndex
from repolens_core.retrieval import CharacterVectors, MiniLM
from repolens_core.service import RepoLens

MAX_MESSAGE_BYTES = 16_384


def send(message):
    print(json.dumps(message, ensure_ascii=True), flush=True)


def worker(service):
    while raw := sys.stdin.buffer.readline(MAX_MESSAGE_BYTES + 1):
        if len(raw) > MAX_MESSAGE_BYTES:
            return 2
        request_id = None
        try:
            message = json.loads(raw)
            if not isinstance(message, dict):
                raise ValueError("Expected a request object.")
            request_id = message.get("id")
            if type(request_id) is not int or request_id < 1:
                raise ValueError("Invalid request ID.")

            def emit(event, payload):
                send({"id": request_id, "event": event, "data": payload})

            if message.get("op") == "index":
                result = service.refresh()
            elif message.get("op") == "query":
                result = service.query(message.get("text"), emit)
            else:
                raise ValueError("Unknown RepoLens operation.")
            emit("result", result)
        except (ValueError, OSError, sqlite3.Error) as error:
            send({"id": request_id, "event": "error", "data": {"message": str(error)}})
    return 0


def main(argv=None):
    if sys.version_info < (3, 12):
        raise SystemExit("RepoLens requires Python 3.12 or later.")
    parser = argparse.ArgumentParser(description="Search a local Python repository with RepoLens.")
    parser.add_argument("path", type=Path)
    parser.add_argument("query", nargs="?")
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--cache", type=Path, help="Folder for the local SQLite vector cache")
    parser.add_argument("--embedding", choices=["character", "minilm"], default="character")
    parser.add_argument("--model-directory", type=Path, help="Optional path to an already downloaded MiniLM model")
    parser.add_argument("--ollama-model", help="Already installed local model, e.g. llama3.2:latest")
    parser.add_argument("--strategy", choices=["bm25", "vector", "hybrid"], default="hybrid")
    parser.add_argument("--top-k", type=int, default=5)
    args = parser.parse_args(argv)
    try:
        embedder = MiniLM(args.model_directory) if args.embedding == "minilm" else CharacterVectors()
        workspace = WorkspaceIndex(args.path, args.cache, embedder)
    except (ImportError, ValueError, OSError, RuntimeError, sqlite3.Error) as error:
        if args.worker:
            send({"id": None, "event": "fatal", "data": {"message": str(error)}})
        else:
            print(f"RepoLens could not start: {error}", file=sys.stderr)
        return 1
    try:
        service = RepoLens(workspace, args.ollama_model)
        if args.worker:
            return worker(service)
        if args.query is None:
            send(service.refresh())
        else:
            events = {}
            result = service.query(args.query, events.__setitem__, args.strategy, args.top_k)
            send({**result, "index": events["index"], "sources": events["sources"]["matches"]})
        return 0
    except (ValueError, OSError, sqlite3.Error) as error:
        print(f"RepoLens: {error}", file=sys.stderr)
        return 1
    finally:
        workspace.close()


if __name__ == "__main__":
    raise SystemExit(main())
