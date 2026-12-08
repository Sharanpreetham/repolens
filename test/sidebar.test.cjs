const assert = require("node:assert/strict");
const { copyFile, mkdir, mkdtemp, rm, readFile, realpath, writeFile } = require("node:fs/promises");
const { readFileSync } = require("node:fs");
const { createRequire } = require("node:module");
const { tmpdir } = require("node:os");
const path = require("node:path");
const { test } = require("node:test");
const { runInNewContext } = require("node:vm");

const root = path.join(__dirname, "..");
const uri = (fsPath) => ({ fsPath, scheme: "file", toString: () => fsPath });
const disposable = { dispose() {} };

class Range {
  constructor(start, startCharacter, end, endCharacter) {
    this.start = { line: start, character: startCharacter };
    this.end = { line: end, character: endCharacter };
  }
}

test("sidebar queries the selected folder and opens only current source ranges", async (t) => {
  const tmp = await mkdtemp(path.join(tmpdir(), "repolens-sidebar-"));
  const sample = path.join(tmp, "sample");
  await mkdir(sample);
  for (const file of ["rates.py", "checkout.py", "tracking.py"]) {
    await copyFile(path.join(root, "demo", "parcel_service", file), path.join(sample, file));
  }
  const trace = [];
  const watcher = {
    ...disposable,
    onDidChange() { return disposable; },
    onDidCreate() { return disposable; },
    onDidDelete() { return disposable; },
  };
  const settings = { get: (key, fallback) => key === "pythonExecutable"
    ? (process.env.REPOLENS_TEST_PYTHON || "python") : fallback };
  const api = {
    Uri: { file: uri, joinPath: (base, ...parts) => uri(path.join(base.fsPath, ...parts)) },
    workspace: {
      isTrusted: true,
      workspaceFolders: [{ uri: uri(sample), name: "Sample" }],
      getConfiguration: () => settings,
      createFileSystemWatcher: () => watcher,
      async openTextDocument(file) {
        const text = await readFile(file.fsPath, "utf8");
        const lines = text.split(/\r?\n/);
        return { uri: file, lineCount: lines.length, isDirty: false, lineAt: (line) => ({ text: lines[line] }) };
      },
    },
    window: {
      async showTextDocument(doc) {
        return {
          set selection(value) { trace.push({ path: doc.uri.fsPath, value }); },
          revealRange() {},
        };
      },
      showWarningMessage(message) { trace.push({ warning: message }); },
    },
    RelativePattern: class {},
    Range,
    Selection: class { constructor(start, end) { this.start = start; this.end = end; } },
    TextEditorRevealType: { InCenter: 0 },
  };
  const compiled = path.join(root, "out", "SidebarProvider.js");
  const moduleExports = {};
  const load = createRequire(compiled);
  runInNewContext(readFileSync(compiled, "utf8"), {
    exports: moduleExports,
    require: (name) => name === "vscode" ? api : load(name),
    setTimeout,
    clearTimeout,
  });
  const provider = new moduleExports.SidebarProvider({
    extensionUri: uri(root),
    globalStorageUri: uri(path.join(tmp, "storage")),
    subscriptions: [],
  });
  t.after(async () => {
    provider.dispose();
    await rm(tmp, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 });
  });
  const output = [];
  let receive;
  let waiter;
  function next(type) {
    return new Promise((resolve, reject) => {
      const timeout = setTimeout(() => reject(new Error("No " + type + " event")), 10_000);
      waiter = (message) => {
        if (message.type === type) {
          clearTimeout(timeout);
          resolve(message);
        } else if (message.type === "error") {
          clearTimeout(timeout);
          reject(new Error(message.message));
        }
      };
    });
  }
  provider.resolveWebviewView({
    webview: {
      cspSource: "vscode-webview:",
      asWebviewUri: (value) => value,
      onDidReceiveMessage(handler) { receive = handler; return disposable; },
      postMessage(value) { output.push(value); waiter?.(value); },
    },
    onDidDispose() {},
  });
  let idle = next("idle");
  receive({ type: "ready" });
  await idle;
  assert.equal(output.find((item) => item.type === "index").files, 3);

  idle = next("idle");
  receive({ type: "ask", text: "delivery_fee" });
  await idle;
  const sources = output.find((item) => item.type === "sources");
  const match = sources.matches[0];
  assert.equal(match.path, "rates.py");
  assert.equal(output.find((item) => item.type === "answer").status, "evidence");

  await provider.receive({ type: "open", id: match.id });
  assert.equal(trace[0].path, await realpath(path.join(sample, "rates.py")));
  assert.equal(trace[0].value.start.line, match.start - 1);

  const file = path.join(sample, "rates.py");
  await writeFile(file, (await readFile(file, "utf8")).replace('"50.00"', '"60.00"'));
  await provider.receive({ type: "open", id: match.id });
  assert.match(trace[1].warning, /file changed/i);

  idle = next("idle");
  receive({ type: "ask", text: "What subtotal qualifies for free delivery?" });
  await idle;
  assert.ok(output.filter((item) => item.type === "sources").at(-1).matches.some(
    (source) => source.text.includes('"60.00"'),
  ));
});
