const vscode = acquireVsCodeApi();
const $ = (id) => document.getElementById(id);
let busy = false;
let ready = false;
let indexSnapshot;
let resultSnapshot;
let question = vscode.getState()?.question ?? "";
$("query").value = question;

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}
function message(type, values = {}) {
  vscode.postMessage({ type, ...values });
}
function setPhase(text) {
  $("phase").hidden = !text;
  $("phase").textContent = text;
}
function controls() {
  $("ask").disabled = busy || !ready || !$("query").value.trim();
  $("refresh").disabled = busy;
  $("cancel").hidden = !busy;
}
function showFreshness() {
  $("stale-results").hidden = !resultSnapshot || resultSnapshot === indexSnapshot;
}
function clearResults() {
  resultSnapshot = undefined;
  showFreshness();
  for (const section of ["sources", "result", "error"]) $(section).hidden = true;
  $("claims").replaceChildren();
  $("matches").replaceChildren();
}
function citation(id, label = id) {
  const button = element("button", label, "citation");
  button.type = "button";
  button.addEventListener("click", () => message("open", { id }));
  return button;
}
function renderSources(matches, retrievalMs) {
  $("matches").replaceChildren();
  $("timing").textContent = retrievalMs + " ms retrieval";
  $("sources").hidden = matches.length === 0;
  for (const match of matches) {
    const card = element("article", undefined, "source");
    const title = citation(match.id, match.path + ":" + match.start + "–" + match.end);
    title.setAttribute("aria-label", "Open " + match.path + " at line " + match.start);
    card.append(title, element("p", match.id + " · " + match.symbol, "symbol"));
    const excerpt = element("details");
    excerpt.append(element("summary", "View excerpt"));
    const pre = element("pre");
    pre.append(element("code", match.text));
    excerpt.append(pre);
    const ranking = element("details");
    ranking.append(element("summary", "Why this source?"));
    const factors = [
      match.lexicalRank ? "BM25 rank " + match.lexicalRank : "No lexical rank",
      match.vectorRank ? "Vector rank " + match.vectorRank : "No vector rank",
      match.similarity === null ? null : "Cosine similarity " + match.similarity,
      "Covers " + Math.round(match.coverage * 100) + "% of the question's words, weighted by rarity",
      "Fusion score " + match.rankScore,
      match.inContext ? "Fits in answer context" : "Outside the context budget",
    ].filter(Boolean);
    const list = element("ul");
    for (const factor of factors) list.append(element("li", factor));
    ranking.append(list);
    if (match.matchedTerms.length) ranking.append(element("p", "Matched: " + match.matchedTerms.join(", ")));
    card.append(excerpt, ranking);
    $("matches").append(card);
  }
}
function renderAnswer(data) {
  $("result").hidden = false;
  $("answer-note").hidden = !data.notice;
  $("answer-note").textContent = data.notice ?? "";
  $("answer-title").textContent = data.status === "answered" ? "Answer"
    : data.status === "evidence" ? "Source evidence" : "Insufficient evidence";
  const claims = $("claims");
  claims.replaceChildren();
  if (data.status === "insufficient") {
    claims.append(element("p", "Try naming a file or symbol, or ask about a more specific behavior."));
  } else {
    for (const claim of data.claims) {
      const row = element("p", claim.text, data.status === "evidence" ? "excerpt" : "claim");
      const links = element("span", undefined, "links");
      for (const id of claim.sources) links.append(citation(id, id));
      row.append(links);
      claims.append(row);
    }
  }
  if (data.generationMs !== null && data.generationMs !== undefined) {
    claims.append(element("small", "Generation: " + (data.generationMs / 1000).toFixed(2) + " s"));
  }
}
$("form").addEventListener("submit", (event) => {
  event.preventDefault();
  const text = $("query").value.trim();
  if (text && !busy && ready) message("ask", { text });
});
$("query").addEventListener("input", () => {
  question = $("query").value;
  vscode.setState({ question });
  controls();
});
$("query").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && (event.ctrlKey || event.metaKey) && !event.isComposing) {
    event.preventDefault();
    $("form").requestSubmit();
  }
});
$("folders").addEventListener("change", (event) => message("select", { id: event.target.value }));
$("refresh").addEventListener("click", () => message("refresh"));
$("cancel").addEventListener("click", () => message("cancel"));
$("demo").addEventListener("click", () => message("demo"));

window.addEventListener("message", ({ data }) => {
  switch (data.type) {
    case "workspace": {
      ready = false;
      busy = false;
      indexSnapshot = undefined;
      clearResults();
      setPhase("");
      const enabled = Boolean(data.selected && data.trusted);
      $("workspace").hidden = !enabled;
      $("setup").hidden = enabled;
      $("setup-text").textContent = data.selected
        ? "Trust this workspace in VS Code to index its saved Python files."
        : "Open a local Python workspace or try the sample repository.";
      $("folders").replaceChildren();
      for (const folder of data.folders) {
        const option = element("option", folder.name);
        option.value = folder.id;
        option.selected = folder.id === data.selected;
        $("folders").append(option);
      }
      $("state").textContent = "Preparing index";
      $("stats").textContent = "";
      $("engine").textContent = "";
      break;
    }
    case "busy":
      busy = true;
      $("error").hidden = true;
      if (data.op === "query") clearResults();
      setPhase(data.op === "index" ? "Indexing saved files…" : "Searching the workspace…");
      break;
    case "index": {
      ready = true;
      indexSnapshot = data.snapshot;
      showFreshness();
      $("state").textContent = data.dirty ? "Saved changes pending" : data.files ? "Index up to date" : "No Python files found";
      const counts = data.files + " files · " + data.chunks + " chunks";
      const updates = data.added + " added · " + data.changed + " changed · " + data.removed + " removed";
      $("stats").textContent = counts + " · " + data.skipped + " skipped" + (data.limited ? " · index limit reached" : "")
        + "\n" + updates + "\n" + data.reused + " vectors reused · " + data.embedded + " embedded · " + data.indexMs + " ms"
        + "\nSnapshot " + data.snapshot + " · checked " + new Intl.DateTimeFormat(undefined, {
          hour: "numeric", minute: "2-digit", second: "2-digit",
        }).format(new Date());
      const vector = data.vectorizer.startsWith("minilm:") ? "MiniLM" : "Character trigrams";
      if (data.modelStatus) {
        $("engine").textContent = "BM25 + " + vector + " · " + (data.model
          ? data.model + " " + data.modelStatus : data.modelStatus);
      }
      break;
    }
    case "dirty":
      $("state").textContent = "Saved changes pending";
      break;
    case "phase":
      setPhase(data.label);
      break;
    case "sources":
      resultSnapshot = indexSnapshot;
      renderSources(data.matches, data.retrievalMs);
      break;
    case "answer":
      renderAnswer(data);
      break;
    case "error":
      $("error").textContent = data.message;
      $("error").hidden = false;
      if (!ready) $("state").textContent = "Index unavailable";
      break;
    case "idle":
      busy = false;
      setPhase("");
      break;
    case "cancelled":
      busy = false;
      setPhase("Cancelled");
      break;
  }
  controls();
});
controls();
message("ready");
