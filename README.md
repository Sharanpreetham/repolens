# RepoLens

![RepoLens replay diagram showing a saved threshold change from 50.00 to 60.00](docs/cover.png)

**Find the source behind an answer.** RepoLens helps developers understand unfamiliar Python repositories from the VS Code sidebar. Ask a question, inspect why each source matched, and open the exact lines in the editor. Save a change and the next query checks the updated code.

The extension includes a sample repository and runs in **source evidence mode** with Python alone. Optional MiniLM embeddings add a semantic retrieval experiment. An installed local Ollama model can turn the retrieved evidence into short answers with source links.

## Try the sample

**[Open the live walkthrough](https://sharanpreetham.github.io/repolens/)** for a replay of the sample in your browser, with captured engine output, a saved edit and an unsupported question. Nothing to install.

1. Install Python **3.12 or later** and VS Code **1.125 or later**. Download `repolens-0.1.1.vsix` from the [v0.1.1 release](https://github.com/Sharanpreetham/repolens/releases/tag/v0.1.1) and install it with VS Code **Extensions: Install from VSIX…**. If your Python command is `python3`, set **RepoLens: Python Executable** in User Settings.
2. Run **RepoLens: Open Sample Repository** from the Command Palette and trust the copy when VS Code asks. Open **RepoLens** in the Activity Bar. Run the sample command again for a fresh copy you can edit.
3. Ask **How does checkout calculate shipping, and when is the base fee waived?** Open a result in `rates.py`, then expand **Why this source?** to inspect the ranks.
4. Change `50.00` to `60.00` in `rates.py` and save. Watch the snapshot change and the previous results get flagged. Ask **What subtotal qualifies for free delivery?** and open the citation for the new threshold.
5. Ask **Where is warehouse refrigeration configured?** to see how RepoLens handles a question unsupported by this repository.

You can also try the same engine from the command line without VS Code:

```shell
python backend/run.py demo/parcel_service "Where is the delivery fee calculated?"
python backend/run.py demo/parcel_service "Where is the delivery fee calculated?" --strategy bm25
```

## How it works

```mermaid
flowchart LR
    V[VS Code sidebar] <-->|messages| H[Extension host]
    H <-->|private stdin/stdout| W[Python worker]
    C[CLI and benchmark] --> E[Shared engine]
    W --> E
    P[Saved Python files] --> E
    E <--> S[(SQLite vector cache)]
    E -. optional .-> M[Local Ollama]
```

- Python AST parsing extracts qualified symbols and source ranges. BM25 and a vector index rank the chunks independently. Reciprocal rank fusion combines the ranks, and the sidebar shows the ingredients of each result.
- The index hashes saved file content before use. An edit, deletion, or rename changes the active snapshot. Unchanged vectors can be reused from SQLite, including after a restart.
- The editor verifies the cited file's content hash before jumping to a line. A citation from an older snapshot asks the user to refresh.
- The worker operates inside a selected, trusted workspace. Git workspaces use Git's standard ignore rules for untracked files, and hidden files, symlinks, and common generated folders are excluded. For a plain folder, RepoLens indexes visible Python source subject to those built-in exclusions.

## Evaluation

**On six published packages** (requests, Flask, Click, HTTPX, NetworkX, Rich), 600 questions. Each question is the first sentence of a function's docstring and the answer is that function. All docstrings are removed before indexing, so a query cannot match its own text.

| Strategy | Recall@1 | Recall@5 | MRR@10 |
| --- | ---: | ---: | ---: |
| BM25 | 39.5% | 67.5% | 0.510 |
| Character trigrams | 38.0% | 65.0% | 0.496 |
| BM25 + character trigrams | 38.3% | **71.0%** | 0.518 |

The hybrid finds the target in the top five 3.5 points more often than BM25 (95% bootstrap interval 0.8 to 6.2). It is not better at rank one. When a question shares no word with the function name (131 questions), hybrid Recall@5 falls to 39.7%. That is the main weakness of lexical retrieval here.

**On three small fixtures written alongside the system**, 30 held-out questions, 24 of them answerable: BM25 and the hybrid both reach 91.0% Recall@5. These fixtures are easier than real code, so treat the table above as the better estimate. They also cover citations, abstention and same-size edits, which the package benchmark does not.

See the [evaluation notes](docs/evaluation.md) for method, timing, failure cases and reproduction commands. Citation integrity measures source location accuracy. It does not measure whether a generated claim follows from the source.

## Optional model modes

- **Ollama answers.** Run Ollama locally and install a model such as `llama3.2:3b`. In VS Code User Settings, set **RepoLens: Ollama Model** to the installed tag. RepoLens connects to `127.0.0.1:11434`, displays source results while generation runs, and checks returned citation IDs before displaying an answer. If local generation fails, the available excerpts stay visible. You can pass `--ollama-model llama3.2:3b` to the CLI as well.
- **MiniLM.** Install `backend/requirements-minilm.txt` with the same interpreter configured in VS Code. Download the [all-MiniLM-L6-v2 model](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) into that user's Hugging Face cache with `hf download sentence-transformers/all-MiniLM-L6-v2`. Set **RepoLens: Embedding** to `minilm`. The CLI accepts `--embedding minilm` and an optional `--model-directory`. Runtime model loading uses the local cache and requires safetensors weights.

## Build and test

From the directory containing this README, with Node.js 24 and npm:

```shell
npm ci
npm test
python -B -m unittest discover -s tests -v
python -B eval/benchmark.py --split holdout --output results.json
python -B eval/docstring_benchmark.py
npm run package
```

The VSIX and SHA-256 checksum appear in `dist/`. For a development run, open this directory in desktop VS Code, build the extension with `npm run compile`, and use the **Run Extension** launch configuration. The editor watches Python files and Git ignore files for changes. Every query checks saved files again for correctness.

Python is the release language. The worker uses bounded scans and linear vector search, and the largest package measured has 282 files. [Engineering decisions, limits, and interview walkthrough](docs/case-study.md).
