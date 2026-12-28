import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from repolens_core.answers import Ollama, context_for, evidence, validate_answer
from repolens_core.index import WorkspaceIndex
from repolens_core.retrieval import CharacterVectors
from repolens_core.service import RepoLens


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name).resolve()
        self.repo = self.base / "repo"
        self.repo.mkdir()
        self.cache = self.base / "cache"
        self.index = self.open(self.repo)

    def open(self, repo):
        index = WorkspaceIndex(repo, self.cache, CharacterVectors())
        self.addCleanup(index.close)
        return index

    def write(self, path, contents):
        file = self.repo / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(contents, encoding="utf-8")
        return file

    def test_same_size_edit_invalidates_and_unchanged_file_reuses(self):
        self.write("rates.py", "def delivery_fee():\n    return 50\n")
        self.write("orders.py", "def quote_order():\n    return 100\n")
        original = self.index.refresh()
        self.write("rates.py", "def delivery_fee():\n    return 60\n")
        changed = self.index.refresh()
        match = self.index.index.search("delivery_fee", 1)[0]
        self.assertIn("return 60", match["text"])
        self.assertNotEqual(original["snapshot"], changed["snapshot"])
        self.assertEqual((1, 1, 1), (changed["changed"], changed["embedded"], changed["reused"]))
        warm = self.open(self.repo).refresh()
        self.assertEqual((0, 2), (warm["embedded"], warm["reused"]))

    def test_rename_delete_and_workspace_isolation(self):
        file = self.write("old.py", "def lookup_delivery():\n    return 'PARCEL'\n")
        self.index.refresh()
        file.rename(self.repo / "new.py")
        renamed = self.index.refresh()
        self.assertEqual((1, 1), (renamed["added"], renamed["removed"]))
        self.assertEqual("new.py", self.index.index.search("lookup_delivery", 1)[0]["path"])
        (self.repo / "new.py").unlink()
        self.assertEqual(1, self.index.refresh()["removed"])
        self.assertEqual([], self.index.index.search("lookup_delivery", 5))
        other = self.base / "other"
        other.mkdir()
        (other / "new.py").write_text("def look_up_titles():\n    return 'BOOK'\n", encoding="utf-8")
        second = self.open(other)
        self.assertEqual(1, second.refresh()["files"])
        self.assertEqual([], second.index.search("PARCEL", 5))

    def test_qualified_symbols_and_decorator_citation(self):
        self.write("scan.py", "class Parcel:\n    @staticmethod\n    def record_scan():\n        return 1\n"
                   "\nclass Depot:\n    def record_scan(self):\n        return 2\n")
        self.index.refresh()
        matches = self.index.index.search("record_scan", 5)
        symbols = {item["symbol"]: item for item in matches}
        self.assertNotEqual(symbols["Parcel.record_scan"]["id"], symbols["Depot.record_scan"]["id"])
        self.assertEqual(2, symbols["Parcel.record_scan"]["start"])
        self.assertTrue(symbols["Parcel.record_scan"]["text"].lstrip().startswith("@staticmethod"))

    def test_every_class_line_is_indexed_once(self):
        source = ("class Config:\n    def load(self):\n        return 1\n\n    RETRY_LIMIT = 7\n\n"
                  "    class Meta:\n        ordering = 'name'\n\n    def save(self):\n        return 2\n\n"
                  "    alias = save\n")
        self.write("config.py", source)
        self.index.refresh()
        chunks = self.index.index.chunks
        covered = sorted(line for chunk in chunks for line in range(chunk.start, chunk.end + 1))
        expected = [number for number, line in enumerate(source.splitlines(), 1) if line.strip()]
        self.assertEqual(expected, covered)
        match = self.index.index.search("RETRY_LIMIT", 1)[0]
        self.assertEqual(("Config", 5, 5), (match["symbol"], match["start"], match["end"]))

    def test_index_limit_thins_every_folder_and_leaves_tests_until_last(self):
        for folder in ("alpha", "beta", "tests", "zeta"):
            for number in range(3):
                self.write(f"{folder}/file{number}.py", f"def {folder}_{number}(): pass")
        with patch("repolens_core.index.MAX_CHUNKS", 6):
            state = self.index.refresh()
        self.assertTrue(state["limited"])
        self.assertEqual(["alpha/file0.py", "alpha/file1.py", "beta/file0.py", "beta/file1.py",
                          "zeta/file0.py", "zeta/file1.py"], list(self.index.files))

    def test_word_endings_match_and_long_symbols_appear_once(self):
        body = "".join(f"    validated_{number} = {number}\n" for number in range(120))
        self.write("orders.py", "def validate_order():\n" + body + "\ndef cancel(): pass\n")
        self.index.refresh()
        matches = self.index.index.search("Where is order validation?", 5)
        self.assertEqual(1, [match["symbol"] for match in matches].count("validate_order"))
        self.assertIn("validation", matches[0]["matchedTerms"])

    def test_git_ignores_untracked_files_and_handles_nested_workspace(self):
        git = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--is-inside-work-tree"], capture_output=True)
        if git.returncode:
            self.skipTest("Git ignore rules require a checkout")
        directory = tempfile.TemporaryDirectory(dir=ROOT / "tests")
        self.addCleanup(directory.cleanup)
        self.repo = Path(directory.name).resolve()
        self.index = self.open(self.repo)
        self.write(".gitignore", "ignored.py\n")
        self.write("ignored.py", "def no_index(): pass")
        self.write("nested/tracked.py", "def quote_order(): pass")
        self.assertEqual(1, self.index.refresh()["files"])
        nested = self.open(self.repo / "nested")
        self.assertEqual(1, nested.refresh()["files"])
        self.assertEqual("tracked.py", nested.index.search("quote_order", 1)[0]["path"])

    def test_hidden_and_symlink_sources_are_excluded(self):
        self.write(".private.py", "def hidden_source(): pass")
        self.write(".cache/python.py", "def cache_source(): pass")
        outside = self.base / "outside.py"
        outside.write_text("def external(): pass", encoding="utf-8")
        try:
            (self.repo / "external.py").symlink_to(outside)
        except OSError:
            pass  # Windows can require developer mode to create symlinks.
        self.assertEqual(0, self.index.refresh()["files"])

    def test_malformed_python_uses_line_ranges_and_out_of_scope_abstains(self):
        self.write("broken.py", "def scheduled_delivery(\n")
        service = RepoLens(self.index)
        events = {}
        answer = service.query("scheduled_delivery", events.__setitem__)
        self.assertEqual("evidence", answer["status"])
        self.assertEqual("<file>", events["sources"]["matches"][0]["symbol"])
        outside = service.query("Which astronauts visited Neptune?", events.__setitem__)
        self.assertEqual("insufficient", outside["status"])

    def test_model_failure_preserves_evidence(self):
        self.write("rates.py", "def delivery_fee(): return 7")
        with patch.object(Ollama, "readiness", return_value="ready"), \
                patch.object(Ollama, "generate", side_effect=TimeoutError):
            result = RepoLens(self.index, "test:local").query("delivery_fee", lambda *_: None)
        self.assertEqual("evidence", result["status"])
        self.assertIn("Showing source excerpts", result["notice"])


class AnswerTests(unittest.TestCase):
    def test_answer_contract_accepts_only_citations_in_included_context(self):
        answer = {"status": "answered", "claims": [{"text": "Delivery is free.", "sources": ["S2"]}]}
        with self.assertRaises(ValueError):
            validate_answer(answer, {"S1"})
        self.assertEqual(answer, validate_answer(answer, {"S1", "S2"}))

    def test_weak_semantic_rank_does_not_bypass_evidence_gate(self):
        match = {"id": "S1", "text": "def invoice_total(): return 50",
                 "matchedTerms": ["invoice"], "coverage": .15, "similarity": .21}
        query = "invoice launch planet"
        self.assertEqual("insufficient", evidence(query, [match], .48)["status"])
        self.assertEqual("evidence", evidence(query, [{**match, "similarity": .60}], .48)["status"])
        # Without vectors, the share of the question that matched decides.
        self.assertEqual("insufficient", evidence(query, [match])["status"])
        self.assertEqual("evidence", evidence(query, [{**match, "coverage": .5}])["status"])

    def test_results_sharing_no_word_with_the_question_are_not_quoted(self):
        good = {"id": "S1", "text": "invoice = 50", "matchedTerms": ["invoice"], "coverage": 1, "similarity": .5}
        weak = {"id": "S2", "text": "planet = 7", "matchedTerms": [], "coverage": 0, "similarity": .1}
        self.assertEqual([["S1"]], [claim["sources"] for claim in evidence("invoice", [good, weak], .4)["claims"]])

    def test_context_budget_preserves_complete_citation_ranges(self):
        match = {"id": "S1", "path": "rates.py", "symbol": "fee", "start": 1, "end": 1,
                 "text": "x" * 20_000}
        smaller = {**match, "id": "S2", "text": "def fee(): return 7"}
        self.assertEqual([smaller], context_for([match, smaller]))

    def test_private_worker_checks_bad_input_and_keeps_serving(self):
        messages = [
            {"id": 1, "op": "query", "text": ""},
            {"id": 2, "op": "query", "text": "delivery_fee"},
        ]
        process = subprocess.run(
            [sys.executable, "-I", "-B", str(ROOT / "backend" / "run.py"),
             str(ROOT / "demo" / "parcel_service"), "--worker"],
            input="\n".join(map(json.dumps, messages)) + "\n", text=True, capture_output=True,
            check=True, timeout=15,
        )
        events = [json.loads(line) for line in process.stdout.splitlines()]
        self.assertEqual("error", events[0]["event"])
        self.assertEqual([("phase", 2), ("index", 2), ("sources", 2), ("result", 2)],
                         [(event["event"], event["id"]) for event in events[1:]])
        self.assertEqual("evidence", events[-1]["data"]["status"])


if __name__ == "__main__":
    unittest.main()
