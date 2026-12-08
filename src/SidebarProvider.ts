import * as vscode from "vscode";
import { createHash, randomBytes } from "node:crypto";
import { readFile, realpath, stat } from "node:fs/promises";
import * as path from "node:path";
import { WorkerClient } from "./WorkerClient";

type Citation = { id: string; path: string; start: number; end: number; revision: string };
type Payload = Record<string, unknown>;

export class SidebarProvider implements vscode.WebviewViewProvider, vscode.Disposable {
  private view?: vscode.WebviewView;
  private folder?: vscode.WorkspaceFolder;
  private worker?: WorkerClient;
  private timer?: NodeJS.Timeout;
  private watchers: vscode.Disposable[] = [];
  private citations = new Map<string, Citation>();
  private running?: symbol;
  private dirty = false;
  private indexed = false;
  private receivedReady = false;
  private state: Payload = {};

  constructor(private readonly context: vscode.ExtensionContext) {}

  resolveWebviewView(view: vscode.WebviewView): void {
    this.view = view;
    this.receivedReady = false;
    const media = vscode.Uri.joinPath(this.context.extensionUri, "media");
    const css = view.webview.asWebviewUri(vscode.Uri.joinPath(media, "sidebar.css"));
    const script = view.webview.asWebviewUri(vscode.Uri.joinPath(media, "sidebar.js"));
    const nonce = randomBytes(16).toString("hex");
    view.webview.options = { enableScripts: true, localResourceRoots: [media] };
    const messaging = view.webview.onDidReceiveMessage((message: unknown) => {
      void this.receive(message);
    });
    view.onDidDispose(() => {
      messaging.dispose();
      if (this.view === view) {
        this.view = undefined;
        this.receivedReady = false;
        this.reset();
      }
    });
    view.webview.html = HTML(view.webview.cspSource, css.toString(), script.toString(), nonce);
  }

  dispose(): void {
    this.reset();
  }

  workspaceChanged(): void {
    if (this.receivedReady) {
      this.select(this.folder?.uri.toString());
    }
  }

  private reset(): void {
    clearTimeout(this.timer);
    this.worker?.stop();
    this.worker = undefined;
    this.running = undefined;
    this.dirty = false;
    this.indexed = false;
    this.state = {};
    this.citations.clear();
    this.watchers.splice(0).forEach((watcher) => watcher.dispose());
  }

  private post(type: string, data: Payload = {}): void {
    void this.view?.webview.postMessage({ type, ...data });
  }

  private select(preferred?: string): void {
    this.reset();
    const folders = (vscode.workspace.workspaceFolders ?? []).filter(({ uri }) => uri.scheme === "file");
    this.folder = folders.find(({ uri }) => uri.toString() === preferred) ?? folders[0];
    this.post("workspace", {
      folders: folders.map(({ uri, name }) => ({ id: uri.toString(), name })),
      selected: this.folder?.uri.toString(), trusted: vscode.workspace.isTrusted,
    });
    const folder = this.folder;
    if (!vscode.workspace.isTrusted || !folder) {
      return;
    }
    const settings = vscode.workspace.getConfiguration("repolens");
    const backend = vscode.Uri.joinPath(this.context.extensionUri, "backend").fsPath;
    const args = [
      "-I", "-B", "-u", path.join(backend, "run.py"), folder.uri.fsPath, "--worker",
      "--cache", vscode.Uri.joinPath(this.context.globalStorageUri, "vectors").fsPath,
      "--embedding", settings.get<string>("embedding", "character"),
    ];
    const model = settings.get<string>("ollamaModel", "").trim();
    if (model) {
      args.push("--ollama-model=" + model);
    }
    this.worker = new WorkerClient(settings.get<string>("pythonExecutable", "python"), args, backend);
    for (const glob of ["**/*.py", "**/.gitignore"]) {
      const watcher = vscode.workspace.createFileSystemWatcher(new vscode.RelativePattern(folder, glob));
      this.watchers.push(watcher, watcher.onDidChange(() => this.saved()),
        watcher.onDidCreate(() => this.saved()), watcher.onDidDelete(() => this.saved()));
    }
    void this.run("index");
  }

  private saved(): void {
    if (!this.indexed) {
      return;
    }
    this.dirty = true;
    this.post("dirty");
    clearTimeout(this.timer);
    this.timer = setTimeout(() => {
      if (!this.running && this.dirty) {
        void this.run("index");
      }
    }, 500);
  }

  private async receive(raw: unknown): Promise<void> {
    if (!raw || typeof raw !== "object") {
      return;
    }
    const message = raw as Payload;
    if (message.type === "ready") {
      this.receivedReady = true;
      this.select(this.folder?.uri.toString());
    } else if (message.type === "demo") {
      await vscode.commands.executeCommand("repolens.openDemo");
    } else if (message.type === "select" && typeof message.id === "string") {
      this.select(message.id);
    } else if (message.type === "cancel" && this.running) {
      const refresh = this.dirty || !this.indexed;
      this.running = undefined;
      this.worker?.stop();
      this.post("cancelled");
      if (refresh) {
        this.saved();
      }
    } else if (message.type === "open" && typeof message.id === "string") {
      await this.openCitation(message.id);
    } else if (message.type === "refresh") {
      await this.run("index");
    } else if (message.type === "ask" && typeof message.text === "string" && message.text.trim().length <= 2000) {
      await this.run("query", message.text.trim());
    }
  }

  private async run(op: "index" | "query", text?: string): Promise<void> {
    if (!this.worker || !vscode.workspace.isTrusted || this.running || (op === "query" && !text)) {
      return;
    }
    const operation = Symbol(op);
    this.running = operation;
    this.dirty = false;
    if (op === "query") {
      this.citations.clear();
    }
    this.post("busy", { op });
    try {
      const result = await this.worker.request(op, { text }, (event, data) => {
        if (this.running !== operation) {
          return;
        }
        if (event === "index") {
          this.showIndex(data);
        } else if (event === "sources" && Array.isArray(data.matches)) {
          for (const match of data.matches as Citation[]) {
            this.citations.set(match.id, match);
          }
          this.post(event, data);
        } else {
          this.post(event, data);
        }
      });
      if (this.running === operation) {
        if (op === "index") {
          this.showIndex(result);
        } else {
          this.post("answer", result);
        }
      }
    } catch (error) {
      if (this.running === operation) {
        this.post("error", { message: error instanceof Error ? error.message : String(error) });
      }
    } finally {
      if (this.running === operation) {
        this.running = undefined;
        this.post("idle");
        if (this.dirty) {
          this.saved();
        }
      }
    }
  }

  private showIndex(data: Payload): void {
    this.indexed = true;
    this.state = { ...this.state, ...data };
    this.post("index", { ...this.state, dirty: this.dirty });
  }

  private async openCitation(id: string): Promise<void> {
    const citation = this.citations.get(id);
    const folder = this.folder;
    if (!citation || !folder || !vscode.workspace.isTrusted) {
      return;
    }
    try {
      const root = await realpath(folder.uri.fsPath);
      const requested = path.resolve(root, citation.path);
      const relative = path.relative(root, requested);
      if (!relative || path.isAbsolute(relative) || relative === ".." || relative.startsWith(".." + path.sep)) {
        throw new Error("Invalid citation path.");
      }
      const actual = await realpath(requested);
      const info = await stat(actual);
      if (path.relative(requested, actual) || !info.isFile() || info.size > 200_000) {
        throw new Error("The cited file changed. Run the question again.");
      }
      const uri = vscode.Uri.file(actual);
      const document = await vscode.workspace.openTextDocument(uri);
      const fingerprint = createHash("sha256").update(await readFile(actual)).digest("hex");
      if (fingerprint !== citation.revision || document.isDirty || citation.end > document.lineCount) {
        throw new Error("The cited file changed. Save the file and run the question again.");
      }
      if (this.folder !== folder || this.citations.get(id) !== citation) {
        return;
      }
      const range = new vscode.Range(citation.start - 1, 0, citation.end - 1, document.lineAt(citation.end - 1).text.length);
      const editor = await vscode.window.showTextDocument(document, { preview: true });
      editor.selection = new vscode.Selection(range.start, range.end);
      editor.revealRange(range, vscode.TextEditorRevealType.InCenter);
    } catch (error) {
      void vscode.window.showWarningMessage(error instanceof Error && error.message.startsWith("The cited file")
        ? error.message : "Could not open the cited source. Refresh the index and ask again.");
    }
  }
}

function HTML(csp: string, css: string, script: string, nonce: string): string {
  return [
    "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>",
    "<meta name='viewport' content='width=device-width, initial-scale=1'>",
    "<meta http-equiv='Content-Security-Policy' content=\"default-src 'none'; style-src " + csp
      + "; script-src 'nonce-" + nonce + "'\">",
    "<link rel='stylesheet' href='" + css + "'><title>RepoLens</title></head><body>",
    "<header><p class='eyebrow'>PYTHON WORKSPACE</p><h1>RepoLens</h1>",
    "<p class='intro'>Ask how the code works. Open the source behind each result.</p></header>",
    "<div id='setup' hidden><p id='setup-text'></p><button id='demo' class='secondary'>Open sample repository</button></div>",
    "<div id='workspace' hidden>",
    "<label for='folders'>Workspace</label><select id='folders'></select>",
    "<section class='status' aria-label='Index status'><div class='status-line'><strong id='state'>Preparing index</strong>",
    "<button id='refresh' class='secondary'>Refresh</button></div><p id='stats'></p><p id='engine'></p></section>",
    "<form id='form'><label for='query'>Question</label>",
    "<textarea id='query' rows='3' maxlength='2000' required placeholder='Where is the delivery fee calculated?'></textarea>",
    "<div class='actions'><button id='ask' type='submit'>Ask RepoLens</button><button id='cancel' type='button' class='secondary' hidden>Cancel</button></div></form></div>",
    "<p id='phase' role='status' aria-live='polite' hidden></p><p id='error' role='alert' hidden></p>",
    "<p id='stale-results' role='status' hidden>These results are from an earlier snapshot. Ask again to see the saved changes.</p>",
    "<section id='result' hidden><h2 id='answer-title'>Evidence</h2><p id='answer-note' hidden></p><div id='claims'></div></section>",
    "<section id='sources' hidden><div class='status-line'><h2>Sources</h2><small id='timing'></small></div><div id='matches'></div></section>",
    "<script nonce='" + nonce + "' src='" + script + "'></script></body></html>",
  ].join("\n");
}
