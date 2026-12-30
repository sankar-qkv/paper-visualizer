// The full journey test:  npm run test:journey
// Starts a second, empty PaperMotion with its own database, storage and workers, uses it in a real
// browser, and removes it again. With --online it starts the version for Vercel and Supabase instead.
// Your own papers and your own running app are never touched.
import { spawn, spawnSync } from "node:child_process";
import { randomBytes } from "node:crypto";
import { createWriteStream, existsSync, mkdirSync, rmSync } from "node:fs";
import { createServer } from "node:net";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { startGemini } from "./fake-gemini.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const FRONTEND = dirname(HERE);
const BACKEND = join(FRONTEND, "..", "backend");
const RESULTS = join(HERE, "results");
const WINDOWS = process.platform === "win32";
const PYTHON =
  process.env.PYTHON ?? join(FRONTEND, "..", "venv", ...(WINDOWS ? ["Scripts", "python.exe"] : ["bin", "python"]));
const NEXT = join(FRONTEND, "node_modules", "next", "dist", "bin", "next");
const PLAYWRIGHT = join(FRONTEND, "node_modules", "@playwright", "test", "cli.js");
const PREFIX = "papermotion-journey-";
const MANIM = "manimcommunity/manim:v0.22.1"; // the same as in backend/app/render.py

const ONLINE = process.argv.includes("--online");
const programs = []; // everything that we started and must stop
let gemini;

function docker(...args) {
  const result = spawnSync("docker", args, { encoding: "utf8", windowsHide: true });
  if (result.status !== 0) throw new Error(`docker ${args[0]} did not work: ${result.stderr || result.error?.message}`);
  return result.stdout.trim();
}

/** Remove our containers, also those of an earlier run that was stopped too early. */
function removeContainers() {
  const names = docker("ps", "-a", "--filter", `name=^${PREFIX}`, "--format", "{{.Names}}");
  if (names) docker("rm", "-f", "-v", ...names.split("\n"));
}

function container(name, port, inside, image, variables = {}, command = []) {
  const settings = Object.entries(variables).flatMap(([key, value]) => ["-e", `${key}=${value}`]);
  docker("run", "-d", "--name", PREFIX + name, "-p", `127.0.0.1:${port}:${inside}`, ...settings, image, ...command);
}

/** Ports that nobody uses, so this can run next to your own app. */
async function freePorts(count) {
  const servers = await Promise.all(
    Array.from({ length: count }, async () => {
      const server = createServer();
      await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
      return server;
    }),
  );
  const ports = servers.map((server) => server.address().port);
  await Promise.all(servers.map((server) => new Promise((resolve) => server.close(resolve))));
  return ports;
}

/** Start a program. What it prints goes to a file in e2e/results. */
function start(name, command, args, cwd, env) {
  const child = spawn(command, args, { cwd, env, windowsHide: true, detached: !WINDOWS });
  const log = createWriteStream(join(RESULTS, `${name}.log`));
  child.stdout.pipe(log, { end: false });
  child.stderr.pipe(log, { end: false });
  const program = { name, child, code: null };
  program.done = new Promise((resolve) => {
    child.on("error", (error) => resolve((program.code = error.message)));
    child.on("exit", (code) => resolve((program.code = code ?? "stopped")));
  });
  programs.push(program);
  return program;
}

function stop({ child, code }) {
  if (code !== null || !child.pid) return;
  // With everything that the program started itself.
  if (WINDOWS) spawnSync("taskkill", ["/T", "/F", "/PID", String(child.pid)], { windowsHide: true });
  else process.kill(-child.pid, "SIGKILL");
}

async function finish(program) {
  if ((await program.done) !== 0) throw new Error(`${program.name} failed. See e2e/results/${program.name}.log`);
}

async function until(name, isReady, program) {
  const end = Date.now() + 60_000;
  while (Date.now() < end) {
    if (program && program.code !== null) throw new Error(`${name} stopped. See e2e/results/${program.name}.log`);
    if (await isReady()) return;
    await new Promise((resolve) => setTimeout(resolve, 300));
  }
  throw new Error(`${name} did not start within a minute. Look in e2e/results`);
}

const answers = (url) => () => fetch(url, { signal: AbortSignal.timeout(3000) }).then((reply) => reply.ok, () => false);
const inside = (name, ...command) => () =>
  spawnSync("docker", ["exec", PREFIX + name, ...command], { windowsHide: true }).status === 0;

function cleanUp() {
  programs.reverse().forEach(stop);
  programs.length = 0;
  gemini?.close();
  gemini?.closeAllConnections();
  try {
    removeContainers();
  } catch (error) {
    console.error(error.message);
  }
}

async function run() {
  for (const [file, what] of [[PYTHON, "The Python of the project"], [PLAYWRIGHT, "Playwright (npm install)"]]) {
    if (!existsSync(file)) throw new Error(`${what} is missing: ${file}`);
  }
  if (!ONLINE) docker("image", "inspect", MANIM, "--format", "ok");
  removeContainers();
  rmSync(RESULTS, { recursive: true, force: true });
  mkdirSync(RESULTS, { recursive: true });

  const [db, s3, redis, qdrant, geminiPort, api, web] = await freePorts(7);
  const secret = randomBytes(16).toString("hex");
  // Every address is set here, so nothing from your .env can send the test to your real data.
  const env = {
    ...process.env,
    DATABASE_URL: `postgresql+psycopg://journey:${secret}@127.0.0.1:${db}/journey`,
    S3_ENDPOINT_URL: `http://127.0.0.1:${s3}`,
    S3_ACCESS_KEY: "journey",
    S3_SECRET_KEY: secret,
    S3_BUCKET: "journey",
    REDIS_URL: `redis://127.0.0.1:${redis}/0`,
    QDRANT_URL: `http://127.0.0.1:${qdrant}`,
    QDRANT_COLLECTION: "journey",
    GEMINI_URL: `http://127.0.0.1:${geminiPort}`,
    GEMINI_API_KEY: "journey",
    PAPERMOTION_API_URL: `http://127.0.0.1:${api}`,
    JOURNEY_URL: `http://localhost:${web}`,
    NEXT_TELEMETRY_DISABLED: "1",
    PYTHONUNBUFFERED: "1",
    ...(ONLINE && { ONLINE: "true", PAPERMOTION_ONLINE: "1", DEMO_EMAIL: "demo@example.com" }),
  };

  console.log("Starting an empty PaperMotion…");
  gemini = await startGemini(geminiPort);
  container("db", db, 5432, ONLINE ? "pgvector/pgvector:pg17" : "postgres:18", { POSTGRES_USER: "journey", POSTGRES_PASSWORD: secret, POSTGRES_DB: "journey" });
  if (!ONLINE) container("redis", redis, 6379, "redis:8");
  if (!ONLINE) container("qdrant", qdrant, 6333, "qdrant/qdrant:v1.21.0", { QDRANT__TELEMETRY_DISABLED: "true" });
  container(
    "storage", s3, 8333, "chrislusf/seaweedfs:4.59",
    { AWS_ACCESS_KEY_ID: "journey", AWS_SECRET_ACCESS_KEY: secret, S3_BUCKET: "journey" },
    ["mini", "-dir=/data", "-webdav=false", "-admin.ui=false"],
  );

  const website = (async () => {
    await finish(start("copy-pdfjs", process.execPath, ["scripts/copy-pdfjs.mjs"], FRONTEND, env));
    await finish(start("build", process.execPath, [NEXT, "build"], FRONTEND, env));
  })();
  const services = (async () => {
    await until("PostgreSQL", inside("db", "pg_isready", "-h", "127.0.0.1", "-U", "journey"));
    if (!ONLINE) {
      await until("Redis", inside("redis", "redis-cli", "ping"));
      await until("Qdrant", answers(`${env.QDRANT_URL}/readyz`));
    }
    await until("The storage", answers(`${env.S3_ENDPOINT_URL}/healthz`));
    await finish(start("migrations", PYTHON, ONLINE ? ["-m", "app.online"] : ["-m", "alembic", "upgrade", "head"], BACKEND, env));
  })();
  await Promise.all([website, services]);

  const python = (name, ...args) => start(name, PYTHON, ["-m", ...args], BACKEND, env);
  const worker = (queue) =>
    python(`worker-${queue}`, "celery", "-A", "app.worker", "worker", "--pool=solo", "-Q", queue, "-n", `journey-${queue}@%h`, "-l", "info");
  const apiProgram = python("api", "uvicorn", "app.main:app", "--port", String(api));
  if (!ONLINE) ["ingestion", "rendering"].forEach(worker);
  const site = ["start", "--hostname", "localhost", "-p", String(web)];
  const webProgram = start("website", process.execPath, [NEXT, ...site], FRONTEND, env);
  await until("The API", answers(`${env.PAPERMOTION_API_URL}/health`), apiProgram);
  await until("The website", answers(`${env.JOURNEY_URL}/login`), webProgram);

  console.log("Using it like a person would. This takes a minute or two…");
  const args = [PLAYWRIGHT, "test", "-c", join(HERE, "playwright.config.ts"), ONLINE ? "online.spec.ts" : "journey.spec.ts"];
  args.push(...process.argv.slice(2).filter((word) => word !== "--online"));
  const browser = spawn(process.execPath, args, { cwd: FRONTEND, env, stdio: "inherit" });
  return new Promise((resolve) => browser.on("exit", (code) => resolve(code ?? 1)));
}

for (const signal of ["SIGINT", "SIGTERM"]) {
  process.on(signal, () => {
    cleanUp();
    process.exit(1);
  });
}

let code = 1;
try {
  code = await run();
  if (code !== 0) console.log("Pictures and logs are in frontend/e2e/results");
} catch (error) {
  console.error(error.message);
} finally {
  console.log("Cleaning up…");
  cleanUp();
}
process.exit(code);
