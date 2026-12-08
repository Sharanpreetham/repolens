"""Capture a replay of the real RepoLens engine against the bundled sample."""

import json
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from repolens_core.index import WorkspaceIndex
from repolens_core.retrieval import CharacterVectors
from repolens_core.service import RepoLens


def capture():
    with TemporaryDirectory() as directory:
        sample = Path(directory) / "parcel_service"
        shutil.copytree(ROOT / "demo" / "parcel_service", sample, ignore=shutil.ignore_patterns("__pycache__"))
        index = WorkspaceIndex(sample, None, CharacterVectors())
        service = RepoLens(index)
        question = "How does checkout calculate shipping, and when is the base fee waived?"
        scenarios = [
            ("1. Inspect evidence", question),
            ("2. Save a threshold change", "What subtotal qualifies for free delivery?"),
            ("3. Ask an unsupported question", "Where is warehouse refrigeration configured?"),
        ]
        runs = []
        try:
            for step, (title, query) in enumerate(scenarios):
                if step == 1:
                    rates = sample / "rates.py"
                    text = rates.read_text(encoding="utf-8").replace('Decimal("50.00")', 'Decimal("60.00")', 1)
                    rates.write_text(text, encoding="utf-8")
                events = {}
                result = service.query(query, events.__setitem__)
                runs.append({"title": title, "question": query, "answer": result,
                             "index": events["index"], **events["sources"]})
        finally:
            index.close()
        return runs


def main():
    runs = json.dumps(capture(), ensure_ascii=True).replace("<", r"\u003c")
    template = (ROOT / "scripts" / "walkthrough.html").read_text(encoding="utf-8")
    path = ROOT / "docs" / "walkthrough.html"
    path.write_text(template.replace("__REPOLENS_RUNS__", runs), encoding="utf-8")
    print(path.relative_to(ROOT))


if __name__ == "__main__":
    main()
