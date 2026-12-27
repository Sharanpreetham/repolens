import ast
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "eval"))
from docstring_benchmark import blank_docstrings, first_sentence, paired_interval

SOURCE = '''"""Module secret."""
class Box:
    """Class secret."""

    def open(self):
        """Lift the secret lid. Then look."""

    async def close(self):
        """
        Lower the secret lid
        carefully.
        """
        return 1

def inline(): "One line secret text here."
'''


class DocstringBenchmarkTests(unittest.TestCase):
    def test_no_docstring_text_survives_and_lines_do_not_move(self):
        blanked, pairs = blank_docstrings(SOURCE)
        self.assertNotIn("secret", blanked)
        def spans(text):
            return [(node.name, node.lineno) for node in ast.walk(ast.parse(text)) if hasattr(node, "name")]
        self.assertEqual(spans(blanked), spans(SOURCE))
        self.assertEqual(pairs, [
            ("Box.open", "Lift the secret lid."),
            ("Box.close", "Lower the secret lid carefully."),
            ("inline", "One line secret text here."),
        ])

    def test_first_sentence_stops_at_the_paragraph(self):
        self.assertEqual(first_sentence("Send a request\n\nMore."), "Send a request")

    def test_identical_strategies_have_a_zero_interval(self):
        rows = [{"ranks": {"a": rank, "b": rank}} for rank in (1, 6, None, 3)]
        self.assertEqual(paired_interval(rows, "a", "b", 0, 100), [0, 0])


if __name__ == "__main__":
    unittest.main()
