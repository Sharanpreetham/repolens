# Changelog

## 0.2.0

- Index class attributes defined after a method. They were previously unsearchable.
- Cover every folder when a repository exceeds the index limit, and double the limit to 12,000 chunks.
- Refuse questions the source does not support far more often: 72.3% of questions from other packages, up from 20.3%.
- Match word endings, and list each long function once.
- Stop hiding good MiniLM results behind a similarity cutoff. BM25 + MiniLM now reaches 77.0% Recall@5 on 600 questions.
- Add a read-only MCP server for coding agents.
- Release under the MIT license.

## 0.1.1

- Flag displayed results from an earlier index snapshot after a saved edit.
- Open a fresh, editable sample each time the demo command runs.

## 0.1.0

- Select a trusted Python workspace and search saved source with a shared CLI and editor engine.
- Inspect BM25 and vector rankings and open citations at their exact source lines.
- Refresh on saved changes and reuse content keyed vectors across sessions.
- Use source evidence immediately, with optional MiniLM embeddings and local Ollama generation.
- Try the bundled Parcel Service workspace or reproduce the retrieval evaluation.

## 0.0.1

- Initial VS Code sidebar and prototype FastAPI search.
