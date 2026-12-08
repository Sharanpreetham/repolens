# Evaluation

The 60-question suite covers exact lookup, paraphrased behavior, multi-file evidence, duplicate method names, and deliberately unsupported questions. Each answerable row identifies one or more expected file and qualified-symbol pairs. The benchmark records SHA-256 fingerprints for the fixtures and the labeling file.

The fixtures are the bundled Parcel Service workspace and two authored projects, Library Loans and Studio Bookings. Each contains three Python source files and about 15 chunks. Each fixture contributes 10 development and 10 held-out questions. These fixtures are small and authored alongside the system. The results estimate behavior on these tasks and require a broader independent corpus before generalizing to real repositories.

| Strategy | Recall@5 | MRR@5 | Valid source ranges | Unsupported abstentions | Answerable abstentions |
| --- | ---: | ---: | ---: | ---: | ---: |
| BM25 | 91.0% | 0.958 | 100% | 6/6 | 4/24 |
| Character trigrams | 77.1% | 0.701 | 100% | 6/6 | 5/24 |
| BM25 + character trigrams | 91.0% | 0.951 | 100% | 6/6 | 4/24 |

**Recall@5** is the mean fraction of each question's required sources retrieved. **MRR@5** measures how early the first labeled source appears. The citation check compares the excerpt to its saved line range and verifies the file hash. Abstention results describe the evidence heuristic. They do not measure the correctness or support of generated explanations.

In Parcel Service, changing 50.00 to 60.00 preserved the file size, changed the snapshot, and reused 14 of 15 vectors. Only the changed chunk was embedded. The warm-start runs reused every vector across all three fixtures.

The two leading strategies tied on recall. BM25 slightly led on MRR. The hybrid missed evidence on questions about borrowing periods and multi-step invoice or return behavior. Questions requiring several sources can receive some relevant evidence without every expected source appearing. These cases inform the next experiment with a larger candidate pool and resolved imports.

The report includes p50 and p95 retrieval latency, cold and warm index times, Python heap allocations, and a same-size edit measurement on the same Windows machine. Heap allocations exclude native model memory. Warm startup still checks and parses sources. SQLite reuses the vectors. The p95 values come from 30 queries per strategy and exclude file scanning, model generation, and UI overhead.

```shell
python -B eval/benchmark.py --split dev
python -B eval/benchmark.py --split holdout --output results.json
python -B eval/benchmark.py --split holdout --embedding minilm --output minilm-results.json
```

The optional MiniLM comparison used the same questions and source revisions. BM25 plus MiniLM reached 91.0% Recall@5 and 0.958 MRR@5. MiniLM alone reached 59.0% Recall@5 and 0.625 MRR@5 at the configured threshold. The semantic hybrid did not improve retrieval recall over BM25 and took longer. This supports keeping MiniLM optional for this release.

The [character report](../eval/results-character.json) and [MiniLM report](../eval/results-minilm.json) include expected sources, ranks, citation counts, and timings for every question.

A live Ollama smoke test with llama3.2:3b returned two supported claims on the checkout question. The first cited the call to delivery_fee and the second cited the free-delivery branch. Other runs abstained or fell back to excerpts, so this smoke test does not estimate generated answer quality.
