# RepoLens independent reviewer guide

**Submission deadline: January 3, 2027.** Send your completed JSON privately to the person who invited you.

Budget 60–90 minutes. You should be comfortable reading Python and following a call across files. Experience with AI or search systems is optional. GitHub's code browser is sufficient for the labeling task.

1. Pick a public GitHub project primarily written in Python that you have not worked on before. Exclude RepoLens and its sample projects. Choose it yourself and confirm that the other reviewer selected a different repository. Prefer a project with several modules and tests that you can explore in the time available.
2. Pin the full commit SHA before writing questions. On GitHub, a permalink to a file at a commit gives you the stable path and line numbers. Base your questions on Python source in that revision.
3. Aim for ten questions. Include two exact lookups, four questions about behavior in natural language, two questions that need multiple files, and two plausible questions with insufficient evidence. Write questions as someone joining the project would ask them. For behavior questions, avoid copying identifiers solely to make the question easier to retrieve.
4. Label the shortest source spans that establish each answer. Use one-based inclusive line numbers and paths relative to the repository root. Include a brief rationale for each question. For an unsupported question, describe where you checked and leave the evidence groups empty.
5. Use a pseudonym such as `reviewer-a`. Submit the completed file before running RepoLens on your chosen repository or seeing the other reviewer's questions. Confirm that your questions and labels can be published under the pseudonym. Send any feedback on running the extension separately.

Use the [JSON template](../eval/reviewer-template.json) and replace the example rows. Use `lookup`, `behavior`, `multi-file`, or `unsupported` for the question kind. Each item in `groups` lists the locations that can establish one required fact. Alternative locations go in the same group. A multi-file question should have a separate required group for each piece of evidence.

For example, to ask how a request timeout is configured and applied, put the configuration value or its equivalent definition in one group. Put the line where the request receives that timeout in a second group.

After submitting your labels, spend five minutes trying the VS Code release. Open the sample or your selected repository, ask a question, and try using a citation. Note one specific point where the workflow was unclear, slow, or broken. Include the action you took, what you expected, and what happened. If the workflow was straightforward, say so.

You can use GitHub to label without installing anything. The optional desktop check uses the published [RepoLens v0.1.1 release](https://github.com/Sharanpreetham/repolens/releases/tag/v0.1.1), desktop VS Code, and Python 3.12 or later. The default workflow does not require an API key.
