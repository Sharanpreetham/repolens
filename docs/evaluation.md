# Evaluation

## Published packages

`eval/docstring_benchmark.py` downloads six pinned wheels from PyPI and samples 100 functions from each (seed 0). The query is the first sentence of the docstring. The only correct answer is that function, matched by file and qualified symbol.

- **Leakage control.** Module, class and function docstrings are blanked before indexing. Line numbers do not move. A unit test checks that no docstring text survives. Comments stay, as they would in a real repository.
- **Exclusions.** Sentences under five words, sentences used by more than one function, and overloaded symbols are dropped because they have no single right answer.
- **Separate tuning set.** Ranking choices were made on six other packages (Werkzeug, Jinja2, Scrapy, marshmallow, Paramiko, pytest) with `--split tune`. Ranking was not changed after the final run on the packages below.

| Questions | Strategy | Recall@1 | Recall@5 | MRR@10 |
| --- | --- | ---: | ---: | ---: |
| All 600 | Random order (expected) | not computed | 0.9% | not computed |
|  | BM25 | 39.3% | 72.5% | 0.529 |
|  | Character trigrams | 37.8% | 65.5% | 0.497 |
|  | BM25 + character trigrams | 39.7% | 72.8% | 0.537 |
|  | MiniLM | 44.8% | 74.3% | 0.573 |
|  | BM25 + MiniLM | 48.7% | 77.0% | 0.607 |
| 131 sharing no word with the function name | Random order (expected) | not computed | 1.0% | not computed |
|  | BM25 | 22.9% | 47.3% | 0.337 |
|  | Character trigrams | 16.8% | 39.7% | 0.261 |
|  | BM25 + character trigrams | 16.0% | 42.0% | 0.284 |
|  | MiniLM | 22.1% | 55.7% | 0.356 |
|  | BM25 + MiniLM | 23.7% | 55.0% | 0.364 |

The paired bootstrap interval for BM25 + MiniLM minus BM25 Recall@5 is +2.0 to +7.3 points on all questions and +1.5 to +13.7 on the 131 harder ones. With character trigrams, the gain over BM25 is no longer established: stemming helped BM25 more than it helped the hybrid.

### What changed since v0.1.1, and what did not help

The v0.1.1 hybrid scored 71.0% Recall@5 on all questions and 39.7% on the harder ones.

| Experiment, on the tuning packages | Outcome |
| --- | --- |
| Remove MiniLM's 0.48 similarity cutoff | Kept. MiniLM alone rose from 24% to 50% Recall@5 on the harder questions. The earlier finding that MiniLM adds nothing came from this setting and from very small fixtures. |
| Normalize word endings | Kept. Hybrid Recall@5 rose from 59.4% to 61.2%. |
| Show each long function once | Kept. A small gain, 58.5% to 59.4%, and less repetition. |
| Add the names of calling functions to each chunk | Rejected. BM25 Recall@5 fell from 55.6% to 53.8%. |
| Weight trigrams by rarity | Rejected. Hybrid Recall@5 fell from 59.4% to 56.2%. |
| Adjust BM25 constants, field weights and the fusion constant | Left alone. Differences were within noise. |

### Refusing unsupported questions

Each package was also asked 100 questions sampled from the other five. "Found but refused" is the cost: questions whose target was in the top five but which were refused anyway.

| Strategy | Other packages' questions refused | Found but refused |
| --- | ---: | ---: |
| v0.1.1 hybrid | 20.3% | 0.9% |
| BM25 | 42.8% | 0.7% |
| BM25 + character trigrams | 72.3% | 0.5% |
| BM25 + MiniLM | 81.2% | 0.6% |

The rule adds similarity to half the matched share of the question. A first version tuned only on docstrings refused 10 of 24 answerable fixture questions, so the floor was lowered using all 60 fixture questions. That means **the fixture refusal counts below are no longer held out**, and the package figures come from a second run with the lowered floor. Questions that share a common word such as "configured" with a large codebase can still get through.

Docstrings are written by people who know the code, so they are not the same as a newcomer's questions. A related function can also be a reasonable answer that this scoring counts as wrong. Per-question ranks are included for [character](../eval/results-docstrings.json) and [MiniLM](../eval/results-docstrings-minilm.json) runs.

```shell
python -B eval/docstring_benchmark.py --output results-docstrings.json
python -B eval/docstring_benchmark.py --embedding minilm --output results-docstrings-minilm.json
```

## Authored fixtures

The 60-question suite covers exact lookup, paraphrased behavior, multi-file evidence, duplicate method names, and deliberately unsupported questions. Each answerable row identifies one or more expected file and qualified-symbol pairs. The benchmark records SHA-256 fingerprints for the fixtures and the labeling file.

The fixtures are the bundled Parcel Service workspace and two authored projects, Library Loans and Studio Bookings. Each contains three Python source files and about 15 chunks. Each fixture contributes 10 development and 10 held-out questions. These fixtures are small and authored alongside the system. The results estimate behavior on these tasks and require a broader independent corpus before generalizing to real repositories.

| Strategy | Recall@5 | MRR@5 | Valid source ranges | Unsupported abstentions | Answerable abstentions |
| --- | ---: | ---: | ---: | ---: | ---: |
| Random order (expected) | 32.6% | 0.199 | n/a | n/a | n/a |
| BM25 | 92.4% | 0.951 | 100% | 6/6 | 3/24 |
| Character trigrams | 77.1% | 0.701 | 100% | 6/6 | 5/24 |
| BM25 + character trigrams | 94.4% | 0.951 | 100% | 6/6 | 5/24 |
| MiniLM | 96.5% | 0.969 | 100% | 6/6 | 3/24 |
| BM25 + MiniLM | 96.5% | 0.948 | 100% | 6/6 | 3/24 |

The random row is the exact expected score of ranking symbols at random, calculated from the size of each index. Fixture indexes hold 15 or 16 symbols, so five random picks find about a third of the answers. The package indexes are far larger, which is why chance is under 1% there.

**Recall@5** is the mean fraction of each question's required sources retrieved. **MRR@5** measures how early the first labeled source appears. The citation check compares the excerpt to its saved line range and verifies the file hash. Abstention results describe the evidence heuristic. They do not measure the correctness or support of generated explanations.

In Parcel Service, changing 50.00 to 60.00 preserved the file size, changed the snapshot, and reused 14 of 15 vectors. Only the changed chunk was embedded. The warm-start runs reused every vector across all three fixtures.

Questions requiring several sources can receive some relevant evidence without every expected source appearing.

The report includes p50 and p95 retrieval latency, cold and warm index times, Python heap allocations, and a same-size edit measurement on the same Windows machine. The saved index times are single runs of indexes that build in under 100 ms, so differences of a few milliseconds are noise. In Studio Bookings the warm run was slower than the cold one (46.8 ms against 46.0 ms). `eval/benchmark.py` now reports the median of five runs of each. Heap allocations exclude native model memory. Warm startup still checks and parses sources. SQLite reuses the vectors. The p95 values come from 30 queries per strategy and exclude file scanning, model generation, and UI overhead.

```shell
python -B eval/benchmark.py --split dev
python -B eval/benchmark.py --split holdout --output results.json
python -B eval/benchmark.py --split holdout --embedding minilm --output minilm-results.json
```

The [character report](../eval/results-character.json) and [MiniLM report](../eval/results-minilm.json) include expected sources, ranks, citation counts, and timings for every question.

A live Ollama smoke test with llama3.2:3b returned two supported claims on the checkout question. The first cited the call to delivery_fee and the second cited the free-delivery branch. Other runs abstained or fell back to excerpts, so this smoke test does not estimate generated answer quality.
