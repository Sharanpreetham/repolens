const assert = require("node:assert/strict");
const path = require("node:path");
const { test } = require("node:test");
const { WorkerClient } = require("../out/WorkerClient");
const root = path.join(__dirname, "..");

test("extension transport runs the bundled worker, cancels, and restarts", async (t) => {
  const backend = path.join(root, "backend");
  const worker = new WorkerClient(process.env.REPOLENS_TEST_PYTHON || "python", [
    "-I", "-B", "-u", path.join(backend, "run.py"),
    path.join(root, "demo", "parcel_service"), "--worker",
  ], backend);
  t.after(() => worker.stop());
  const events = [];
  const first = await worker.request("query", { text: "delivery_fee" }, (event, data) => events.push([event, data]));
  assert.equal(first.status, "evidence");
  assert.deepEqual(events.map(([event]) => event), ["phase", "index", "sources"]);
  const source = events[2][1].matches[0];
  assert.equal(source.path, "rates.py");
  assert.equal(source.symbol, "delivery_fee");
  assert.ok(source.start < source.end);
  const pending = worker.request("query", { text: "quote_order" }, () => {});
  worker.stop();
  await assert.rejects(pending, /Cancelled/);
  const index = await worker.request("index", {}, () => {});
  assert.equal(index.files, 3);
});
