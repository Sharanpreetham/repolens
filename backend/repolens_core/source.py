"""Read saved Python sources and preserve stable, navigable symbol references."""

import ast
import hashlib
import os
import subprocess
import tokenize
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

MAX_FILE_BYTES = 200_000
MAX_FILES = 2_000
MAX_SOURCE_BYTES = 20_000_000
EXCLUDED = {"node_modules", "vendor", "venv", "env", "__pycache__", "build", "dist"}


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class Chunk:
    path: str
    symbol: str
    start: int
    end: int
    text: str
    revision: str

    @property
    def id(self) -> str:
        return f"{self.path}:{self.start}:{self.end}:{self.symbol}"

    @property
    def search_text(self) -> str:
        return f"{self.path}\n{self.symbol}\n{self.text}"


def _chunks(path: str, text: str, revision: str) -> list[Chunk]:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if lines[-1:] == [""]:
        lines.pop()
    if not lines:
        return []
    output = []

    def append(symbol: str, start: int, end: int, size: int = 50) -> None:
        for first in range(start, end + 1, size):
            last = min(first + size - 1, end)
            excerpt = "\n".join(lines[first - 1:last])
            if excerpt.strip():
                output.append(Chunk(path, symbol, first, last, excerpt, revision))

    try:
        tree = ast.parse(text, filename=path)
    except (SyntaxError, ValueError, RecursionError):
        append("<file>", 1, len(lines), 30)
        return output

    def visit(node: ast.AST, parents: tuple[str, ...]) -> None:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            parents = (*parents, node.name)
            first = min([node.lineno, *(item.lineno for item in node.decorator_list)])
            last = node.end_lineno or node.lineno
            if isinstance(node, ast.ClassDef):
                # The class header is useful evidence. Its members get separate chunks.
                first_method = next(
                    (item for item in node.body if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))),
                    None,
                )
                if first_method is not None:
                    last = min([first_method.lineno, *(item.lineno for item in first_method.decorator_list)]) - 1
            append(".".join(parents), first, last)
        for child in ast.iter_child_nodes(node):
            visit(child, parents)

    def is_symbol(node: ast.AST) -> bool:
        return isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))

    try:
        gap = 1
        for node in tree.body:
            if is_symbol(node):
                start = min([node.lineno, *(item.lineno for item in node.decorator_list)])
                append("<module>", gap, start - 1)
                gap = (node.end_lineno or node.lineno) + 1
            visit(node, ())
        append("<module>", gap, len(lines))
    except RecursionError:
        output.clear()
        append("<file>", 1, len(lines), 30)
    return output


def _git_paths(root: Path) -> list[str] | None:
    try:
        proc = subprocess.run(
            ["git", "-c", "core.fsmonitor=false", "-C", str(root), "ls-files", "-z",
             "--cached", "--others", "--exclude-standard", "--", "*.py"],
            capture_output=True, check=True, timeout=5,
            env={key: value for key, value in os.environ.items() if key.upper() not in {"GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE"}},
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return sorted(set(os.fsdecode(proc.stdout).split("\0")) - {""})


def paths(root: Path):
    listed = _git_paths(root)
    if listed is not None:
        yield from listed
        return
    # Fail explicitly if a Git workspace cannot be enumerated under its ignore rules.
    if any((parent / ".git").exists() for parent in (root, *root.parents)):
        raise ValueError("Could not list files in this Git workspace. Check that Git is available.")
    for directory, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = sorted(
            name for name in dirs
            if not name.startswith(".") and name not in EXCLUDED
            and not (Path(directory) / name).is_junction()
            and not (Path(directory) / name).is_symlink()
        )
        for name in sorted(files):
            if name.endswith(".py"):
                yield (Path(directory) / name).relative_to(root).as_posix()


def read_source(root: Path, relative: str) -> bytes | None:
    path = root / relative
    if Path(relative).is_absolute() or not path.is_relative_to(root) or any(
        part.startswith(".") or part in EXCLUDED for part in Path(relative).parts
    ):
        return None
    try:
        if path.resolve(strict=True) != path or not path.is_file() or path.is_symlink():
            return None
        with path.open("rb") as handle:
            data = handle.read(MAX_FILE_BYTES + 1)
        return data if len(data) <= MAX_FILE_BYTES else None
    except OSError:
        return None


def parse(path: str, data: bytes, revision: str) -> list[Chunk]:
    encoding, _ = tokenize.detect_encoding(BytesIO(data).readline)
    return _chunks(path, data.decode(encoding), revision)
