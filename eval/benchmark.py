"""Compare retrieval strategies against source annotations on authored fixtures."""

import argparse
import hashlib
import json
import math
import os
import platform
import shutil
import tracemalloc
import sys
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from repolens_core.answers import evidence
from repolens_core.index import WorkspaceIndex
from repolens_core.retrieval import CharacterVectors, MiniLM

FIXTURES = {
    "parcel_service": ROOT / "demo" / "parcel_service",
    "library": ROOT / "eval" / "fixtures" / "library",
    "studio": ROOT / "eval" / "fixtures" / "studio",
}


def p95(values):
    return sorted(values)[math.ceil(.95 * len(values)) - 1]


def get_labels(match):
    return f"{match['path']}:{match['symbol']}"


def evaluate(root, cases, cache, embedder):
    index = WorkspaceIndex(root, cache, embedder)
    cold = index.refresh()
    state = index.index
    index.close()
    warm_index = WorkspaceIndex(root, cache, embedder)
    warm = warm_index.refresh()
    warm_index.close()
    source_files = {file.relative_to(root).as_posix(): file.read_bytes() for file in root.rglob("*.py")}
    content_id = hashlib.sha256(b"".join(
        path.encode() + b"\0" + data + b"\0" for path, data in sorted(source_files.items())
    )).hexdigest()
    results = []
    for strategy in ["bm25", "vector", "hybrid"]:
        for case in cases:
            start = perf_counter()
            matches = state.search(case["query"], 5, strategy)
            search_ms = (perf_counter() - start) * 1000
            threshold = embedder.threshold if strategy != "bm25" and isinstance(embedder, MiniLM) else None
            answer = evidence(case["query"], matches, threshold)
            wanted = set(case["expected"])
            ranking = [get_labels(match) for match in matches]
            hit = next((i for i, label in enumerate(ranking, 1) if label in wanted), None)
            valid = 0
            for match in matches:
                data = source_files[match["path"]]
                lines = data.decode().splitlines()
                cited = "\n".join(lines[match["start"] - 1:match["end"]])
                valid += int(cited == match["text"] and hashlib.sha256(data).hexdigest() == match["revision"])
            results.append({
                "id": case["id"], "strategy": strategy, "expected": case["expected"], "ranking": ranking,
                "recall": len(wanted.intersection(ranking)) / len(wanted) if wanted else None,
                "reciprocalRank": (1 / hit if hit else 0.0) if wanted else None,
                "abstained": answer["status"] == "insufficient", "validCitations": valid,
                "citations": len(matches), "searchMs": round(search_ms, 4),
            })
    tracemalloc.start()
    try:
        heap_index = WorkspaceIndex(root, None, embedder)
        try:
            heap_index.refresh()
            _, heap_peak = tracemalloc.get_traced_memory()
        finally:
            heap_index.close()
    finally:
        tracemalloc.stop()
    return {
        "pythonHeapPeakBytes": heap_peak, "revision": content_id, "files": cold["files"], "chunks": cold["chunks"],
        "coldMs": cold["indexMs"], "warmMs": warm["indexMs"],
        "warmReused": warm["reused"],
    }, results


def incremental_probe(cache, embedder):
    sample = cache / "edited-fixture"
    shutil.copytree(FIXTURES["parcel_service"], sample, ignore=shutil.ignore_patterns("__pycache__"))
    index = WorkspaceIndex(sample, cache, embedder)
    try:
        before = index.refresh()
        rates = sample / "rates.py"
        original = rates.read_bytes()
        edited = original.replace(b'Decimal("50.00")', b'Decimal("60.00")', 1)
        if edited == original:
            raise ValueError("The benchmark fixture no longer has its original threshold.")
        rates.write_bytes(edited)
        after = index.refresh()
        return {
            "before": before["snapshot"], "after": after["snapshot"],
            "indexMs": after["indexMs"], "reused": after["reused"], "embedded": after["embedded"],
            "changed": after["changed"], "sameByteCount": len(edited) == len(original),
        }
    finally:
        index.close()


def aggregate(rows):
    answerable = [row for row in rows if row["expected"]]
    unsupported = [row for row in rows if not row["expected"]]
    search = [row["searchMs"] for row in rows]
    return {
        "recallAt5": round(sum(row["recall"] for row in answerable) / len(answerable), 4),
        "mrrAt5": round(sum(row["reciprocalRank"] for row in answerable) / len(answerable), 4),
        "citationValidity": round(sum(row["validCitations"] for row in rows) / max(1, sum(row["citations"] for row in rows)), 4),
        "unsupportedAbstention": f"{sum(row['abstained'] for row in unsupported)}/{len(unsupported)}",
        "answerableAbstention": f"{sum(row['abstained'] for row in answerable)}/{len(answerable)}",
        "p50Ms": round(median(search), 3),
        "p95Ms": round(p95(search), 3),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=["dev", "holdout", "all"], default="holdout")
    parser.add_argument("--embedding", choices=["character", "minilm"], default="character")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    label_data = (ROOT / "eval" / "questions.json").read_bytes()
    cases = [case for case in json.loads(label_data) if args.split in {"all", case["split"]}]
    embedder = MiniLM() if args.embedding == "minilm" else CharacterVectors()
    report = {
        "split": args.split, "questions": len(cases), "vectorizer": embedder.name,
        "labelsSha256": hashlib.sha256(label_data).hexdigest(),
        "runtime": {"os": platform.platform(), "python": platform.python_version(),
                    "cpu": platform.processor() or platform.machine(), "logicalCores": os.cpu_count()},
        "fixtures": {}, "metrics": {}, "queries": [],
    }
    with TemporaryDirectory() as directory:
        for repo, root in FIXTURES.items():
            metadata, rows = evaluate(root, [case for case in cases if case["repo"] == repo], Path(directory), embedder)
            report["fixtures"][repo] = metadata
            report["queries"].extend(rows)
        report["sameSizeEdit"] = incremental_probe(Path(directory), embedder)
    for strategy in ("bm25", "vector", "hybrid"):
        report["metrics"][strategy] = aggregate([row for row in report["queries"] if row["strategy"] == strategy])
    result = json.dumps(report, indent=2) + "\n"
    if args.output:
        args.output.write_text(result, encoding="utf-8")
        print(json.dumps(report["metrics"], indent=2))
    else:
        print(result, end="")


if __name__ == "__main__":
    main()
