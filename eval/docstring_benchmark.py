"""Measure retrieval on published Python packages the RepoLens author did not write.

Query:  the first sentence of a function's docstring.
Target: that function.
Every docstring is blanked out before indexing, otherwise the query would match its own text.
Line numbers are preserved, so targets are still checked by file and symbol.

Refusal is measured by also asking each package questions sampled from the other packages.
A few of those may have a fair answer anyway, so a perfect refusal rate is not expected.
"""

import argparse
import ast
import json
import random
import re
import subprocess
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from repolens_core.answers import evidence
from benchmark import random_ranking
from repolens_core.index import WorkspaceIndex
from repolens_core.retrieval import CharacterVectors, MiniLM, words

# Pinned so the corpus is the same on every run.
PACKAGES = ["requests==2.32.3", "flask==3.0.3", "click==8.1.7", "httpx==0.27.2", "networkx==3.3", "rich==13.9.2"]
# Retrieval settings are chosen on these. The packages above are only for the final measurement.
TUNING_PACKAGES = ["werkzeug==3.0.4", "jinja2==3.1.4", "scrapy==2.11.2", "marshmallow==3.22.0",
                   "paramiko==3.5.0", "pytest==8.3.3"]
STRATEGIES = ("bm25", "vector", "hybrid")
FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)


def first_sentence(doc: str) -> str:
    paragraph = " ".join(doc.strip().split("\n\n")[0].split())
    return re.split(r"(?<=[.!?])\s", paragraph)[0]


def blank_docstrings(text: str) -> tuple[str, list[tuple[str, str]]]:
    """Return source without docstrings and (qualified symbol, query) pairs."""
    lines = text.splitlines(keepends=True)
    found = []

    def visit(node, parents):
        if isinstance(node, (ast.ClassDef, *FUNCTIONS)):
            parents = (*parents, node.name)
        if isinstance(node, (ast.Module, ast.ClassDef, *FUNCTIONS)):
            doc = ast.get_docstring(node)
            if doc is not None:
                literal = node.body[0]
                if isinstance(node, FUNCTIONS):
                    found.append((".".join(parents), first_sentence(doc)))
                for number in range(literal.lineno - 1, literal.end_lineno):
                    ending = "\n" if lines[number].endswith("\n") else ""
                    # A placeholder keeps the body valid when the docstring was all of it.
                    keep = " " * literal.col_offset + "..." if number == literal.lineno - 1 else ""
                    if number == literal.lineno - 1 and lines[number][:literal.col_offset].strip():
                        keep = lines[number][:literal.col_offset] + "..."
                    lines[number] = keep + ending
        for child in ast.iter_child_nodes(node):
            visit(child, parents)

    visit(ast.parse(text), ())
    return "".join(lines), found


def prepare(wheel: Path, target: Path) -> list[dict]:
    """Write docstring-free sources and return unambiguous questions."""
    candidates = []
    with ZipFile(wheel) as archive:
        for name in sorted(archive.namelist()):
            if not name.endswith(".py") or "/tests/" in name or ".dist-info/" in name:
                continue
            source, pairs = blank_docstrings(archive.read(name).decode("utf-8"))
            destination = target / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(source, encoding="utf-8")
            candidates += [{"label": f"{name}:{symbol}", "query": query} for symbol, query in pairs]
    queries = Counter(item["query"] for item in candidates)
    labels = Counter(item["label"] for item in candidates)
    chosen = []
    for item in candidates:
        name = item["label"].rsplit(":", 1)[1].rsplit(".", 1)[-1]
        # Skip vague one-liners, repeated text and overloads: none has a single right answer.
        if len(item["query"].split()) < 5 or queries[item["query"]] > 1 or labels[item["label"]] > 1:
            continue
        # Flag queries that share any word with the function name, the easy case.
        item["sharesNameWord"] = bool(set(words(name)) & set(words(item["query"])))
        chosen.append(item)
    return chosen


def evaluate(job) -> dict:
    wheel, others, limit, seed, embedding = job
    foreign = []
    for other in others:
        with TemporaryDirectory() as directory:
            foreign += prepare(other, Path(directory))
    with TemporaryDirectory() as directory:
        root = Path(directory).resolve()
        questions = prepare(wheel, root)
        questions = random.Random(seed).sample(questions, min(limit, len(questions)))
        own = {question["query"] for question in questions}
        foreign = [question["query"] for question in foreign if question["query"] not in own]
        foreign = random.Random(seed).sample(foreign, min(limit, len(foreign)))
        embedder = MiniLM() if embedding == "minilm" else CharacterVectors()
        index = WorkspaceIndex(root, None, embedder)
        try:
            stats = index.refresh()
            indexed = {f"{chunk.path}:{chunk.symbol}" for chunk in index.index.chunks}
            chance = dict(zip(("recallAt5", "mrrAt5"), random_ranking(1, len(indexed))))
            rows = []

            def refuses(query, strategy, matches):
                floor = None if strategy == "bm25" else embedder.evidence_floor
                return evidence(query, matches[:5], floor)["status"] == "insufficient"

            for question in questions:
                if question["label"] not in indexed:
                    raise ValueError(f"Target was not indexed: {question['label']}")
                ranks, refused = {}, {}
                for strategy in STRATEGIES:
                    matches = index.index.search(question["query"], 10, strategy)
                    labels = [f"{match['path']}:{match['symbol']}" for match in matches]
                    refused[strategy] = refuses(question["query"], strategy, matches)
                    ranks[strategy] = labels.index(question["label"]) + 1 if question["label"] in labels else None
                rows.append({**question, "package": wheel.name.split("-")[0], "ranks": ranks, "refused": refused,
                             "random": chance})
            foreign_refused = {strategy: sum(refuses(query, strategy, index.index.search(query, 5, strategy))
                                             for query in foreign) for strategy in STRATEGIES}
        finally:
            index.close()
    return {"foreign": len(foreign), "foreignRefused": foreign_refused,
            "package": wheel.name, "files": stats["files"], "chunks": stats["chunks"],
            "limited": stats["limited"], "rows": rows}


def summarize(rows: list[dict]) -> dict:
    def metrics(strategy):
        ranks = [row["ranks"][strategy] for row in rows]
        return {
            "recallAt1": round(sum(rank == 1 for rank in ranks) / len(rows), 3),
            "recallAt5": round(sum(rank is not None and rank <= 5 for rank in ranks) / len(rows), 3),
            "mrrAt10": round(sum(1 / rank for rank in ranks if rank) / len(rows), 3),
        }
    chance = {key: round(sum(row["random"][key] for row in rows) / len(rows), 4) for key in rows[0]["random"]}
    return {"questions": len(rows), "random": chance, **{strategy: metrics(strategy) for strategy in STRATEGIES}}


def refusal(rows: list[dict], packages: list[dict]) -> dict:
    """Refusals of other packages' questions (wanted) and of questions whose answer was found (unwanted)."""
    report = {}
    for strategy in STRATEGIES:
        found = [row for row in rows if row["ranks"][strategy] and row["ranks"][strategy] <= 5]
        report[strategy] = {
            "foreignRefused": round(sum(package["foreignRefused"][strategy] for package in packages)
                                    / sum(package["foreign"] for package in packages), 3),
            "foundButRefused": round(sum(row["refused"][strategy] for row in found) / len(found), 3),
        }
    return report


def paired_interval(rows: list[dict], left: str, right: str, seed: int, rounds: int = 2000) -> list[float]:
    """95% bootstrap interval for the Recall@5 difference, resampling questions."""
    def hit(row, strategy):
        return row["ranks"][strategy] is not None and row["ranks"][strategy] <= 5
    differences = [hit(row, left) - hit(row, right) for row in rows]
    rng = random.Random(seed)
    means = sorted(sum(rng.choices(differences, k=len(rows))) / len(rows) for _ in range(rounds))
    return [round(means[int(rounds * .025)], 3), round(means[int(rounds * .975)], 3)]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--per-package", type=int, default=100)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--embedding", choices=["character", "minilm"], default="character")
    parser.add_argument("--split", choices=["test", "tune"], default="test")
    parser.add_argument("--wheels", type=Path, help="Folder to keep downloaded wheels in and reuse")
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    pins = PACKAGES if args.split == "test" else TUNING_PACKAGES
    with TemporaryDirectory() as directory:
        folder = args.wheels / args.split if args.wheels else Path(directory)
        if len(list(folder.glob("*.whl"))) != len(pins):
            subprocess.run([sys.executable, "-m", "pip", "download", "--quiet", "--no-deps",
                            "--only-binary=:all:", "--dest", str(folder), *pins], check=True)
        wheels = sorted(folder.glob("*.whl"))
        jobs = [(wheel, [other for other in wheels if other != wheel], args.per_package, args.seed, args.embedding) for wheel in wheels]
        with ProcessPoolExecutor(args.workers) as pool:
            packages = list(pool.map(evaluate, jobs))
    rows = [row for package in packages for row in package.pop("rows")]
    report = {
        "split": args.split, "seed": args.seed, "vectorizer": args.embedding, "pins": pins, "packages": packages,
        "overall": summarize(rows),
        "noNameOverlap": summarize([row for row in rows if not row["sharesNameWord"]]),
        "refusal": refusal(rows, packages),
        "perPackage": {name: summarize([row for row in rows if row["package"] == name])
                       for name in sorted({row["package"] for row in rows})},
        "hybridMinusBm25RecallAt5": {
            "all": paired_interval(rows, "hybrid", "bm25", args.seed),
            "noNameOverlap": paired_interval([row for row in rows if not row["sharesNameWord"]], "hybrid", "bm25", args.seed),
        },
    }
    print(json.dumps(report, indent=2))
    if args.output:
        args.output.write_text(json.dumps({**report, "questions": rows}, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
