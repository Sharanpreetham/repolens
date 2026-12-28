# RepoLens engineering case study

A developer opening an unfamiliar repository can find a symbol with text search. Questions about behavior require connecting that symbol to its callers and reading enough source to verify the answer. RepoLens puts the answers and the evidence in the same editor.

## Decisions and tradeoffs

| Decision | Benefit and cost |
| --- | --- |
| One engine for the CLI, extension and benchmark | Test the code people actually use. The extension packages a Python worker and needs a local Python installation. |
| Private worker protocol | The extension manages its own process and can cancel work. It needs to restart the worker after cancellation, then reuse the disk cache. |
| Content hashes on saved files | Same-size edits, renames, and deletions cannot leave obsolete vectors in the live index. A query scans saved files before searching, so latency includes disk IO on larger repositories. |
| Qualified symbols and source spans | Duplicate names stay distinct. Source snapshots let the editor detect a stale citation. A structural citation validates location and integrity rather than proving that a model claim follows from the code. |
| Lexical and vector baselines | The benchmark can expose when the vector signal adds no measurable value. The default character encoder keeps the demo self-contained and works on spelling variation. MiniLM is the semantic option. |
| Evidence first | Search results appear while a local model generates. Verified citation IDs are displayed with completed claims; generated tokens stay buffered. Source evidence remains available without inference. |

The current engine scans local Python source and supports up to 5,000 candidate files, 50 MB of content, 200 KB per file, and 12,000 chunks per workspace. It reports when a cap is reached, and thins every folder evenly instead of dropping the end of the alphabet. The scanner uses Python AST ranges with a line fallback for syntax errors. It has no cross-file symbol resolver. Unsaved edits must be saved before indexing. The evidence gate is heuristic and may abstain on answerable questions or surface weak matches. The extension supports desktop VS Code and workspace trust.

## Three-minute interview walkthrough

| Time | What to show |
| --- | --- |
| 0:00–0:25 | Open Parcel Service and describe trying to understand an unfamiliar checkout flow. |
| 0:25–1:25 | Ask how checkout calculates shipping, open the cited range, and show why the ranker retrieved it. |
| 1:25–2:10 | Change the free delivery threshold from 50 to 60, save, and verify that the previous results are flagged. Ask what subtotal qualifies and open the updated citation. |
| 2:10–2:35 | Ask about warehouse refrigeration. Show the insufficient evidence state. |
| 2:35–3:00 | Show the package benchmark. Explain how a similarity cutoff made MiniLM look useless, how a separate tuning set exposed it, and which ideas were rejected. |

Use an independent evaluation corpus as the next quality check. Expand the labeled questions across larger repositories and record generated claim support separately from source integrity. Ask three developers to try the bundled example without coaching and record where setup or navigation slows them down.
