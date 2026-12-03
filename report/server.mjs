#!/usr/bin/env node
// Temp Check report: copies the moods from a BUSY Bar into a file on this computer and shows them on a web page.
//
//   node report/server.mjs                          # a BUSY Bar on USB (http://10.0.4.20)
//   node report/server.mjs --bar 192.168.1.42 --key <HTTP API password>   # a BUSY Bar on Wi-Fi
//   node report/server.mjs --bar 127.0.0.1:8640     # BUSY Bar Emulator
//   node report/server.mjs --once                   # sync and exit, no web page
//
// Then open http://localhost:8787. Nothing leaves this computer: the page is served on 127.0.0.1 only, and the
// only request made is to the BUSY Bar. Every day ever synced stays in the data file, even after the bar drops it.

import { createServer } from "node:http";
import { readFile, writeFile, rename, mkdir } from "node:fs/promises";
import { homedir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const APP_ID = "dev.mortzart.tempcheck";
const STORAGE_PATH = `/ext/apps_data/jsrunner/${APP_ID}.localstorage.json`;
const HERE = dirname(fileURLToPath(import.meta.url));

function parseArgs(argv) {
  const opts = {
    bar: process.env.TEMPCHECK_BAR || "10.0.4.20",
    key: process.env.TEMPCHECK_KEY || "",
    port: Number(process.env.TEMPCHECK_PORT || 8787),
    data: process.env.TEMPCHECK_DATA || join(homedir(), ".temp-check", "moods.json"),
    once: false,
  };
  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    const value = () => {
      const v = argv[++i];
      if (v === undefined) fail(`${arg} needs a value`);
      return v;
    };
    if (arg === "--bar") opts.bar = value();
    else if (arg === "--key") opts.key = value();
    else if (arg === "--port") opts.port = Number(value());
    else if (arg === "--data") opts.data = value();
    else if (arg === "--once") opts.once = true;
    else if (arg === "--help" || arg === "-h") {
      console.log(readHelp());
      process.exit(0);
    } else fail(`unknown option ${arg} (try --help)`);
  }
  if (!Number.isInteger(opts.port) || opts.port < 1 || opts.port > 65535) fail("--port must be 1..65535");
  opts.bar = opts.bar.replace(/^https?:\/\//, "").replace(/\/+$/, "");
  return opts;
}

function readHelp() {
  return `Temp Check report

  node report/server.mjs [--bar <address>] [--key <password>] [--port <n>] [--data <file>] [--once]

  --bar    the BUSY Bar's address. Default 10.0.4.20 (on USB). Wi-Fi: its IP. Emulator: 127.0.0.1:8640
  --key    the bar's HTTP API password, if it has one (Wi-Fi). Or set TEMPCHECK_KEY
  --port   the web page's port on this computer. Default 8787
  --data   where the moods are kept. Default ~/.temp-check/moods.json
  --once   sync once and exit`;
}

function fail(message) {
  console.error(`temp-check report: ${message}`);
  process.exit(2);
}

const opts = parseArgs(process.argv.slice(2));

// ---- local data file -------------------------------------------------------------------------

/** { format: 1, days: { "2026-12-03": 4, ... }, lastSync: ISO string | null } */
async function loadStore() {
  try {
    const store = JSON.parse(await readFile(opts.data, "utf8"));
    if (store && typeof store.days === "object") return { format: 1, days: store.days, lastSync: store.lastSync ?? null };
  } catch (err) {
    if (err.code !== "ENOENT") throw new Error(`can't read ${opts.data}: ${err.message}`);
  }
  return { format: 1, days: {}, lastSync: null };
}

async function saveStore(store) {
  await mkdir(dirname(opts.data), { recursive: true });
  const tmp = `${opts.data}.tmp`;
  const sorted = Object.fromEntries(Object.entries(store.days).sort(([a], [b]) => a.localeCompare(b)));
  await writeFile(tmp, JSON.stringify({ ...store, days: sorted }, null, 2) + "\n", { mode: 0o600 });
  await rename(tmp, opts.data);
}

// ---- the bar ---------------------------------------------------------------------------------

/** The app's log as the bar has it: "20261203:4,20261204:5" -> { "2026-12-03": 4, ... }. */
async function readBar() {
  const url = `http://${opts.bar}/api/storage/read?path=${encodeURIComponent(STORAGE_PATH)}`;
  const headers = opts.key ? { "X-API-Token": opts.key } : {};
  let res;
  try {
    res = await fetch(url, { headers, signal: AbortSignal.timeout(5000) });
  } catch (err) {
    const why = err.name === "TimeoutError" ? "timed out" : err.cause?.code ?? err.cause?.errors?.[0]?.code ?? err.cause?.message ?? err.message;
    throw new Error(`the BUSY Bar at ${opts.bar} didn't answer (${why})`);
  }
  if (res.status === 401 || res.status === 403) throw new Error(`the BUSY Bar at ${opts.bar} wants its HTTP API password (--key)`);
  // No file yet: Temp Check hasn't saved a mood on this bar.
  if (res.status === 400 || res.status === 404) return {};
  if (!res.ok) throw new Error(`the BUSY Bar at ${opts.bar} answered ${res.status}`);
  const file = JSON.parse(await res.text());
  const days = {};
  for (const part of String(file?.data?.log ?? "").split(",")) {
    const m = /^(\d{4})(\d{2})(\d{2}):([1-5])$/.exec(part.trim());
    if (m) days[`${m[1]}-${m[2]}-${m[3]}`] = Number(m[4]);
  }
  return days;
}

/** Copies the bar's days into the file. The bar wins for a day it has; days it has dropped stay. */
async function sync() {
  const store = await loadStore();
  const fromBar = await readBar();
  let added = 0;
  let changed = 0;
  for (const [day, value] of Object.entries(fromBar)) {
    if (store.days[day] === undefined) added++;
    else if (store.days[day] !== value) changed++;
    store.days[day] = value;
  }
  store.lastSync = new Date().toISOString();
  await saveStore(store);
  return { added, changed, onBar: Object.keys(fromBar).length, total: Object.keys(store.days).length };
}

// ---- web page --------------------------------------------------------------------------------

function send(res, status, type, body) {
  res.writeHead(status, { "Content-Type": type, "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff" });
  res.end(body);
}

const LABELS = ["", "Awful", "Bad", "Okay", "Good", "Great"];

async function handle(req, res) {
  const { pathname } = new URL(req.url, "http://localhost");
  if (req.method === "GET" && (pathname === "/" || pathname === "/index.html")) {
    return send(res, 200, "text/html; charset=utf-8", await readFile(join(HERE, "index.html")));
  }
  if (req.method === "GET" && pathname === "/api/data") {
    const store = await loadStore();
    return send(res, 200, "application/json", JSON.stringify({ ...store, bar: opts.bar, file: opts.data }));
  }
  if (req.method === "POST" && pathname === "/api/sync") {
    let result;
    try {
      result = { ok: true, ...(await sync()) };
    } catch (err) {
      result = { ok: false, error: err.message };
    }
    const store = await loadStore();
    return send(res, 200, "application/json", JSON.stringify({ ...store, bar: opts.bar, file: opts.data, sync: result }));
  }
  if (req.method === "GET" && pathname === "/moods.csv") {
    const store = await loadStore();
    const rows = Object.entries(store.days)
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([day, v]) => `${day},${v},${LABELS[v]}`);
    res.setHeader("Content-Disposition", 'attachment; filename="temp-check-moods.csv"');
    return send(res, 200, "text/csv; charset=utf-8", ["date,mood,label", ...rows].join("\n") + "\n");
  }
  send(res, 404, "text/plain", "not found");
}

if (opts.once) {
  try {
    const r = await sync();
    console.log(`Synced from ${opts.bar}: ${r.added} new, ${r.changed} changed, ${r.total} days in ${opts.data}`);
  } catch (err) {
    fail(err.message);
  }
} else {
  const server = createServer((req, res) =>
    handle(req, res).catch((err) => {
      console.error(err);
      send(res, 500, "text/plain", "error");
    }),
  );
  server.on("error", (err) => fail(err.code === "EADDRINUSE" ? `port ${opts.port} is taken (--port)` : err.message));
  server.listen(opts.port, "127.0.0.1", () => {
    console.log(`Temp Check report: http://localhost:${opts.port}`);
    console.log(`BUSY Bar: ${opts.bar}   moods kept in: ${opts.data}`);
  });
}
