const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const { runInNewContext } = require("node:vm");

test("a saved edit marks displayed evidence stale until it is queried again", () => {
  const nodes = new Map();
  function node() {
    return {
      hidden: true, value: "", listeners: {},
      replaceChildren() {}, append() {},
      addEventListener(name, listener) { this.listeners[name] = listener; },
    };
  }
  let receive;
  const document = {
    createElement: node,
    getElementById(id) {
      if (!nodes.has(id)) nodes.set(id, node());
      return nodes.get(id);
    },
  };
  const window = { addEventListener(_, listener) { receive = listener; } };
  const vscode = { getState: () => ({}), postMessage() {} };
  const script = readFileSync(path.join(__dirname, "..", "media", "sidebar.js"), "utf8");
  runInNewContext(script, { window, document, acquireVsCodeApi: () => vscode });
  const event = (type, data = {}) => receive({ data: { ...data, type } });
  const index = (snapshot) => event("index", {
    snapshot, files: 3, chunks: 15, skipped: 0, added: 0, changed: 0, removed: 0,
    reused: 15, embedded: 0, indexMs: 12, vectorizer: "character",
  });
  const answer = () => {
    event("sources", { matches: [], retrievalMs: 0.8 });
    event("answer", { status: "insufficient", generationMs: null });
  };

  index("before");
  answer();
  index("before");
  assert.equal(nodes.get("stale-results").hidden, true);

  index("after");
  assert.equal(nodes.get("stale-results").hidden, false);
  assert.equal(nodes.get("result").hidden, false);

  event("busy", { op: "query" });
  index("after");
  answer();
  assert.equal(nodes.get("stale-results").hidden, true);
  assert.equal(nodes.get("result").hidden, false);
});
