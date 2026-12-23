import { chmodSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { createServer } from "node:net";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import { LalfClient } from "../src/client.js";
import { FakeLogServer, waitFor } from "./fake-log-server.js";

const servers: FakeLogServer[] = [];
const clients: LalfClient[] = [];
const tmpDirs: string[] = [];

afterEach(async () => {
  for (const client of clients.splice(0)) await client.stop();
  for (const server of servers.splice(0)) await server.stop();
  for (const dir of tmpDirs.splice(0)) rmSync(dir, { recursive: true, force: true });
});

async function startServer(opts: ConstructorParameters<typeof FakeLogServer>[0] = {}) {
  const server = new FakeLogServer(opts);
  servers.push(server);
  await server.start();
  return server;
}

function makeClient(port: number, overrides: Partial<ConstructorParameters<typeof LalfClient>[0]> = {}) {
  const failoverDir = mkdtempSync(join(tmpdir(), "lalf-test-"));
  tmpDirs.push(failoverDir);
  const client = new LalfClient({
    host: "127.0.0.1",
    port,
    client: "pm-terminal-bridge",
    connectTimeoutSec: 0.2,
    failoverTimeoutSec: 0.3,
    failoverDir,
    ...overrides,
  });
  clients.push(client);
  return client;
}

const info = (message: string) => ({ level: "INFO" as const, logger: "terminal-bridge", message });

describe("startup probe", () => {
  it("attaches when the server completes a handshake", async () => {
    const server = await startServer();
    const client = makeClient(server.port);

    expect(await client.attach()).toBe(true);
    expect(client.state).toBe("CONNECTED");
    expect(server.framesOfType("HELLO")).toHaveLength(1);
  });

  it("reports failure when the server closes the connection, leaving the caller on stdout", async () => {
    const server = await startServer();
    server.setAvailable(false);
    const client = makeClient(server.port);

    expect(await client.attach()).toBe(false);
    expect(client.state).toBe("IDLE");
    expect(server.connectionCount).toBe(1);
  });

  it("keeps the port reserved during an outage and recovers on the same port", async () => {
    const server = await startServer();
    server.setAvailable(false);
    const contender = createServer();
    try {
      await expect(new Promise<void>((resolve, reject) => {
        contender.once("error", reject);
        contender.listen(server.port, "127.0.0.1", resolve);
      })).rejects.toMatchObject({ code: "EADDRINUSE" });
    } finally {
      if (contender.listening) await new Promise<void>((resolve) => contender.close(() => resolve()));
    }

    server.setAvailable(true);
    expect(await makeClient(server.port).attach()).toBe(true);
  });

  it("gives up on a server that accepts but never answers", async () => {
    const server = await startServer({ silent: true });
    const client = makeClient(server.port);

    const started = Date.now();
    expect(await client.attach()).toBe(false);
    // Must be bounded by connectTimeoutSec — startup can never hang on this.
    expect(Date.now() - started).toBeLessThan(1000);
  });

  it("does not retry a failed probe in the background", async () => {
    const server = await startServer({ silent: true });
    const client = makeClient(server.port);
    await client.attach();

    await new Promise((resolve) => setTimeout(resolve, 400));
    expect(server.connectionCount).toBe(1);
  });
});

describe("steady state", () => {
  it("ships a queued record as a LOG frame with its payload intact", async () => {
    const server = await startServer();
    const client = makeClient(server.port);
    await client.attach();

    client.log(info("bridge startup complete"));
    await waitFor(() => server.framesOfType("LOG").length === 1, 2000, "the LOG frame");

    const frame = server.framesOfType("LOG")[0];
    expect(frame?.payload).toBe("bridge startup complete");
    expect(frame?.fields).toMatchObject({ LEVEL: "INFO", LOGGER: "terminal-bridge", SEQ: "1" });
  });

  it("numbers records sequentially from one", async () => {
    const server = await startServer();
    const client = makeClient(server.port);
    await client.attach();

    client.log(info("a"));
    client.log(info("b"));
    client.log(info("c"));
    await waitFor(() => server.framesOfType("LOG").length === 3, 2000, "three LOG frames");

    expect(server.framesOfType("LOG").map((f) => f.fields["SEQ"])).toEqual(["1", "2", "3"]);
  });

  it("keeps a multi-line message in one frame rather than splitting it", async () => {
    const server = await startServer();
    const client = makeClient(server.port);
    await client.attach();

    const message = "CALF reconnect failed\nTraceback:\n  at uplink.ts:120";
    client.log({ ...info(message), level: "ERROR" });
    await waitFor(() => server.framesOfType("LOG").length === 1, 2000, "the LOG frame");

    expect(server.framesOfType("LOG")[0]?.payload).toBe(message);
  });

  it("sends a heartbeat once the connection has been idle for HBINT", async () => {
    const server = await startServer({ hbint: 1 });
    const client = makeClient(server.port);
    await client.attach();

    await waitFor(() => server.framesOfType("HB").length >= 1, 3000, "a heartbeat");
  });

  it("does not queue anything while healthy", async () => {
    const server = await startServer();
    const client = makeClient(server.port);
    await client.attach();

    client.log(info("x"));
    await waitFor(() => server.framesOfType("LOG").length === 1, 2000, "the LOG frame");
    expect(client.queueDepth).toBe(0);
  });
});

describe("reconnect", () => {
  it("queues records while the connection is down and drains them on reconnect", async () => {
    const server = await startServer();
    const client = makeClient(server.port, { failoverTimeoutSec: 10 });
    await client.attach();

    server.dropConnections();
    await waitFor(() => client.state === "RECONNECTING", 2000, "the drop to be noticed");

    client.log(info("during outage"));
    expect(client.queueDepth).toBe(1);

    await waitFor(() => client.state === "CONNECTED", 4000, "the reconnect");
    await waitFor(
      () => server.framesOfType("LOG").some((f) => f.payload === "during outage"),
      2000,
      "the backlog to drain",
    );
    expect(client.queueDepth).toBe(0);
  });

  it("re-handshakes rather than resuming the dead session", async () => {
    const server = await startServer();
    const client = makeClient(server.port, { failoverTimeoutSec: 10 });
    await client.attach();

    server.dropConnections();
    await waitFor(() => client.state === "RECONNECTING", 2000, "the drop to be noticed");
    await waitFor(() => client.state === "CONNECTED", 4000, "the reconnect");
    expect(server.framesOfType("HELLO").length).toBeGreaterThanOrEqual(2);
  });

  it("bounds the backlog, dropping newest and counting what was lost", async () => {
    const server = await startServer();
    const client = makeClient(server.port, { failoverTimeoutSec: 10, queueMaxSize: 3 });
    await client.attach();

    server.dropConnections();
    await waitFor(() => client.state === "RECONNECTING", 2000, "the drop to be noticed");

    for (let i = 0; i < 6; i += 1) client.log(info(`record-${i}`));
    expect(client.queueDepth).toBe(3);
    expect(client.droppedCount).toBe(3);

    // Oldest preserved: the three that survived are the first three.
    await waitFor(() => client.state === "CONNECTED", 4000, "the reconnect");
    await waitFor(() => server.framesOfType("LOG").length === 3, 2000, "the backlog to drain");
    expect(server.framesOfType("LOG").map((f) => f.payload)).toEqual(["record-0", "record-1", "record-2"]);
  });
});

describe("failover", () => {
  async function failedOverClient() {
    const server = await startServer();
    const client = makeClient(server.port, { failoverTimeoutSec: 0.3 });
    await client.attach();
    server.setAvailable(false);
    await waitFor(() => client.state === "FAILED_OVER", 5000, "failover");
    return client;
  }

  it("switches to a local file once the grace window is exhausted", async () => {
    const client = await failedOverClient();
    client.log(info("after failover"));

    await waitFor(
      () => readFileSync(client.fallbackPath, "utf8").includes("after failover"),
      5000,
      "the record to reach the file",
    );
  });

  it("writes a marker line naming the file it switched to", async () => {
    const client = await failedOverClient();

    await waitFor(() => readFileSync(client.fallbackPath, "utf8").length > 0, 5000, "the marker line");
    const contents = readFileSync(client.fallbackPath, "utf8");
    expect(contents).toContain("pm-log-srv unreachable");
    expect(contents).toContain(client.fallbackPath);
  });

  it("writes the queued backlog to the file rather than discarding it", async () => {
    const server = await startServer();
    const client = makeClient(server.port, { failoverTimeoutSec: 0.3 });
    await client.attach();
    server.setAvailable(false);

    await waitFor(() => client.state === "RECONNECTING", 2000, "the drop to be noticed");
    client.log(info("queued before failover"));

    await waitFor(() => client.state === "FAILED_OVER", 5000, "failover");
    await waitFor(
      () => readFileSync(client.fallbackPath, "utf8").includes("queued before failover"),
      5000,
      "the backlog to reach the file",
    );
  });

  it("never re-probes the server for the rest of the run", async () => {
    const server = await startServer();
    const client = makeClient(server.port, { failoverTimeoutSec: 0.3 });
    await client.attach();
    server.setAvailable(false);
    await waitFor(() => client.state === "FAILED_OVER", 5000, "failover");

    const connectionCount = server.connectionCount;
    server.setAvailable(true);

    await new Promise((resolve) => setTimeout(resolve, 600));
    expect(client.state).toBe("FAILED_OVER");
    expect(server.connectionCount).toBe(connectionCount);
  });

  it("names the file after the instance when one is configured", async () => {
    const server = await startServer();
    const client = makeClient(server.port, { instance: "b" });
    expect(client.fallbackPath.endsWith("pm-terminal-bridge-b.log")).toBe(true);
  });
});

describe("a failover file that cannot be written (L047)", () => {
  function captureStderr() {
    const lines: string[] = [];
    const spy = vi.spyOn(process.stderr, "write").mockImplementation((chunk: string | Uint8Array) => {
      lines.push(String(chunk));
      return true;
    });
    return { text: () => lines.join(""), restore: () => spy.mockRestore() };
  }

  async function failOver(failoverDir: string) {
    const server = await startServer();
    const client = makeClient(server.port, { failoverTimeoutSec: 0.3, failoverDir });
    await client.attach();
    server.setAvailable(false);
    await waitFor(() => client.state === "FAILED_OVER", 5000, "failover");
    return client;
  }

  it("keeps the process alive and logs to stderr when the directory cannot be made", async () => {
    const dir = mkdtempSync(join(tmpdir(), "lalf-test-"));
    tmpDirs.push(dir);
    const notADirectory = join(dir, "not-a-directory");
    writeFileSync(notADirectory, "");
    const stderr = captureStderr();
    try {
      const client = await failOver(join(notADirectory, "logs"));
      expect(() => client.log(info("after failover"))).not.toThrow();
      expect(stderr.text()).toContain("after failover");
      expect(stderr.text()).toContain("logging to stderr");
    } finally {
      stderr.restore();
    }
  });

  it("logs to stderr when the file cannot be opened", async () => {
    const dir = mkdtempSync(join(tmpdir(), "lalf-test-"));
    tmpDirs.push(dir);
    chmodSync(dir, 0o500);
    const stderr = captureStderr();
    try {
      const client = await failOver(dir);
      await waitFor(() => stderr.text().includes("logging to stderr"), 5000, "the open to fail");
      client.log(info("after the open failed"));
      expect(stderr.text()).toContain("after the open failed");
    } finally {
      stderr.restore();
      chmodSync(dir, 0o700);
    }
  });
});
