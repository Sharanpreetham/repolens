import { spawn, ChildProcessWithoutNullStreams } from "node:child_process";
import { createInterface } from "node:readline";

type Payload = Record<string, unknown>;
type EventHandler = (event: string, data: Payload) => void;
type Pending = {
  id: number;
  handler: EventHandler;
  resolve: (data: Payload) => void;
  reject: (error: Error) => void;
  timer: NodeJS.Timeout;
};

export class WorkerClient {
  private process?: ChildProcessWithoutNullStreams;
  private pending?: Pending;
  private nextId = 0;

  constructor(
    private readonly executable: string,
    private readonly args: string[],
    private readonly cwd: string,
  ) {}

  request(op: "index" | "query", data: Payload, handler: EventHandler): Promise<Payload> {
    if (this.pending) {
      return Promise.reject(new Error("RepoLens is already working."));
    }
    try {
      this.process ??= this.start();
    } catch {
      return Promise.reject(new Error("Could not start Python. Check RepoLens: Python Executable."));
    }
    const child = this.process;
    const id = ++this.nextId;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => this.stop("The operation timed out. Try again."), 120_000);
      this.pending = { id, handler, resolve, reject, timer };
      child.stdin.write(JSON.stringify({ ...data, id, op }) + "\n", (error) => {
        if (error && this.process === child) {
          this.stop("Could not communicate with the RepoLens worker.");
        }
      });
    });
  }

  stop(message = "Cancelled."): void {
    const child = this.process;
    this.process = undefined;
    child?.stdin.end();
    child?.kill();
    const pending = this.takePending();
    pending?.reject(new Error(message));
  }

  private takePending(): Pending | undefined {
    const pending = this.pending;
    this.pending = undefined;
    if (pending) {
      clearTimeout(pending.timer);
    }
    return pending;
  }

  private start(): ChildProcessWithoutNullStreams {
    const child = spawn(this.executable, this.args, { cwd: this.cwd, windowsHide: true });
    const reader = createInterface({ input: child.stdout });
    child.stderr.resume();
    child.stdin.on("error", () => {});
    child.on("error", () => {
      if (this.process === child) {
        this.stop("Could not start Python. Install Python 3.12+ or set RepoLens: Python Executable.");
      }
    });
    child.on("close", () => {
      reader.close();
      if (this.process === child) {
        this.stop("The RepoLens worker stopped. Check Python 3.12+ and your model settings.");
      }
    });
    reader.on("line", (line: string) => {
      if (this.process !== child || line.length > 4_000_000) {
        return;
      }
      // Optional libraries can write diagnostics to stdout. Only accept protocol events.
      try {
        const message = JSON.parse(line);
        const pending = this.pending;
        if (!pending || !message?.data || typeof message.data !== "object") {
          return;
        }
        if (message.event === "fatal" && message.id === null) {
          this.stop(String(message.data.message));
        } else if (message.id === pending.id) {
          if (message.event === "result") {
            this.takePending()?.resolve(message.data);
          } else if (message.event === "error") {
            this.takePending()?.reject(new Error(String(message.data.message)));
          } else if (["phase", "index", "sources"].includes(message.event)) {
            pending.handler(message.event, message.data);
          }
        }
      } catch (error) {
        if (!(error instanceof SyntaxError)) {
          this.stop("Could not process the worker response.");
        }
      }
    });
    return child;
  }
}
