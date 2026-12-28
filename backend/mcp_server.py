"""Expose RepoLens search to coding agents over the Model Context Protocol (stdio).

    python backend/mcp_server.py path/to/repository

The server is read-only, serves the one repository named on the command line, and needs only Python.
"""

import argparse
import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from repolens_core import __version__
from repolens_core.index import WorkspaceIndex
from repolens_core.retrieval import CharacterVectors, MiniLM
from repolens_core.service import MAX_QUERY, RepoLens

PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
MAX_MESSAGE_BYTES = 1_000_000
SEARCH = {
    "name": "search_code",
    "title": "Search Python source",
    "description": (
        "Find the Python functions, classes and module code that best match a question about this repository. "
        "Use it when you know the behavior but not the name to grep for. Returns exact file and line ranges with "
        "their source, read from the files as saved now. Says so when nothing is close enough to the question."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "query": {"type": "string", "minLength": 1, "maxLength": MAX_QUERY,
                      "description": "A question or description of the behavior, or a symbol name."},
            "limit": {"type": "integer", "minimum": 1, "maximum": 10, "default": 5},
        },
        "required": ["query"],
        "additionalProperties": False,
    },
    "annotations": {"readOnlyHint": True, "openWorldHint": False},
}


class RpcError(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code


def search(service: RepoLens, arguments: object) -> dict:
    try:
        if not isinstance(arguments, dict) or arguments.keys() - {"query", "limit"}:
            raise ValueError("Pass a query and an optional limit.")
        events = {}
        result = service.query(arguments.get("query"), events.__setitem__, limit=arguments.get("limit", 5))
    except (ValueError, OSError, sqlite3.Error) as error:
        # Tool failures go back to the model so it can correct the call.
        return {"content": [{"type": "text", "text": str(error)}], "isError": True}
    matches = events["sources"]["matches"]
    blocks = [f"{match['path']}:{match['start']}-{match['end']} ({match['symbol']})\n{match['text']}" for match in matches]
    if result["status"] == "insufficient":
        blocks = ["No source in this repository is close enough to the question to count as evidence."]
        if matches:
            blocks.append("Nearest names, probably unrelated: " + ", ".join(
                f"{match['path']}:{match['start']} ({match['symbol']})" for match in matches))
    if events["index"]["limited"]:
        blocks.append("Note: this repository exceeds the index limit, so some files were not searched.")
    return {"content": [{"type": "text", "text": "\n\n".join(blocks)}], "isError": False}


def handle(service: RepoLens, method: str, params: dict) -> dict:
    if method == "initialize":
        requested = params.get("protocolVersion")
        return {
            "protocolVersion": requested if requested in PROTOCOLS else PROTOCOLS[0],
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "repolens", "version": __version__},
        }
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": [SEARCH]}
    if method == "tools/call":
        if params.get("name") != SEARCH["name"]:
            raise RpcError(-32602, "Unknown tool.")
        return search(service, params.get("arguments"))
    raise RpcError(-32601, "Method not found.")


def reply(request_id, **body):
    print(json.dumps({"jsonrpc": "2.0", "id": request_id, **body}), flush=True)


def serve(service: RepoLens) -> int:
    while raw := sys.stdin.buffer.readline(MAX_MESSAGE_BYTES + 1):
        if len(raw) > MAX_MESSAGE_BYTES:
            return 2
        if not raw.strip():
            continue
        try:
            message = json.loads(raw)
        except ValueError:
            reply(None, error={"code": -32700, "message": "Parse error."})
            continue
        if not isinstance(message, dict) or not isinstance(message.get("method"), str):
            reply(None, error={"code": -32600, "message": "Invalid request."})
            continue
        if "id" not in message:
            continue  # Notifications need no reply.
        params = message.get("params", {})
        try:
            if not isinstance(params, dict):
                raise RpcError(-32602, "Expected params to be an object.")
            reply(message["id"], result=handle(service, message["method"], params))
        except RpcError as error:
            reply(message["id"], error={"code": error.code, "message": str(error)})
    return 0


def main(argv=None) -> int:
    if sys.version_info < (3, 12):
        raise SystemExit("RepoLens requires Python 3.12 or later.")
    parser = argparse.ArgumentParser(description="Serve RepoLens search to coding agents over MCP.")
    parser.add_argument("path", type=Path, help="Repository to search")
    parser.add_argument("--cache", type=Path, help="Folder for the local SQLite vector cache")
    parser.add_argument("--embedding", choices=["character", "minilm"], default="character")
    parser.add_argument("--model-directory", type=Path, help="Optional path to an already downloaded MiniLM model")
    args = parser.parse_args(argv)
    try:
        embedder = MiniLM(args.model_directory) if args.embedding == "minilm" else CharacterVectors()
        workspace = WorkspaceIndex(args.path, args.cache, embedder)
    except (ImportError, ValueError, OSError, RuntimeError, sqlite3.Error) as error:
        print(f"RepoLens could not start: {error}", file=sys.stderr)
        return 1
    try:
        return serve(RepoLens(workspace))
    finally:
        workspace.close()


if __name__ == "__main__":
    raise SystemExit(main())
