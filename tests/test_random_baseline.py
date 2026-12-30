import sys
import unittest
from itertools import permutations
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "eval"))
from benchmark import random_ranking


class RandomBaselineTest(unittest.TestCase):
    def test_matches_every_possible_ordering(self):
        for relevant, total, k in ((1, 6, 5), (2, 6, 3), (3, 5, 5), (2, 3, 5)):
            recall = reciprocal = count = 0
            for order in permutations(range(total)):
                hits = [rank for rank, item in enumerate(order[:k], 1) if item < relevant]
                recall += len(hits) / relevant
                reciprocal += 1 / hits[0] if hits else 0
                count += 1
            expected = random_ranking(relevant, total, k)
            self.assertAlmostEqual(expected[0], recall / count)
            self.assertAlmostEqual(expected[1], reciprocal / count)


if __name__ == "__main__":
    unittest.main()
