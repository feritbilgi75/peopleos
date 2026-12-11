/*
 * PeopleOS service worker (FR-ESS-008, PDF 1.2.5 "through web and mobile portals").
 *
 * What it does: keeps the APP SHELL so the app opens without a network: the HTML page, the
 * hashed JS/CSS/font files under /assets/, the brand files and the manifest.
 *
 * What it never does (security, written down because it is the whole point):
 *   - It never touches /api/ or /health: no fetch handler answers them, the browser sends
 *     them straight to the network. A signed-in answer (pay, leave, personal data) is therefore
 *     never stored by the app, so nothing can leak after sign-out or on a shared phone.
 *   - It never touches a request that is not a GET, so a write is never queued or replayed:
 *     offline, a write simply fails (the page says so).
 *   - It stores only same-origin responses to an allow-listed set of static paths, and refuses
 *     JSON, error pages and responses marked no-store or private.
 *
 * Updates: the byte content of this file changes with every build (BUILD below is stamped by
 * vite.config.ts), so the browser installs the new worker next to the old one and keeps it
 * waiting. The page shows "Update available"; only the user's tap sends SKIP_WAITING.
 * Old caches (same prefix, other build id) are deleted when the new worker activates.
 */
const BUILD = "__BUILD_ID__";
const PREFIX = "peopleos-shell-";
const CACHE = PREFIX + BUILD;
const SHELL_KEY = "/";
const MAX_FILES = 400; // upper bound for the install-time crawl of the build output

const STATIC_FILES = ["/favicon.svg", "/manifest.webmanifest"];
const STATIC_DIRS = ["/assets/", "/brand/"];

/** Paths that must always go to the network and never be stored. Checked before anything else. */
function isNeverCached(pathname) {
  return pathname === "/api" || pathname.startsWith("/api/") || pathname === "/health" || pathname.startsWith("/health/");
}

/** The only paths this worker may store. */
function isStatic(pathname) {
  if (isNeverCached(pathname)) return false;
  return STATIC_FILES.includes(pathname) || STATIC_DIRS.some((d) => pathname.startsWith(d));
}

/** A response is stored only when it is a plain, successful static answer. */
function isStorable(res) {
  if (!res || !res.ok || res.status !== 200 || res.type !== "basic" || res.redirected) return false;
  const type = (res.headers.get("content-type") || "").toLowerCase();
  // JSON = data (the manifest is JSON too, by its own media type); HTML for an asset = the SPA fallback for a missing file
  if ((type.includes("json") && !type.includes("manifest")) || type.includes("text/html")) return false;
  const control = (res.headers.get("cache-control") || "").toLowerCase();
  return !control.includes("no-store") && !control.includes("private");
}

/** Same-origin static paths named in a text (HTML attributes, JS strings, CSS url()). */
function staticPathsIn(text) {
  const found = new Set();
  const re = /(?:["'(=]\s*)\/?((?:assets|brand)\/[A-Za-z0-9_.\-@]+\.[A-Za-z0-9]+|favicon\.svg|manifest\.webmanifest)/g;
  let m;
  while ((m = re.exec(text)) !== null) {
    const path = "/" + m[1];
    if (/\.(woff|ttf|otf|eot)$/i.test(path)) continue; // browsers that run a worker load woff2
    if (isStatic(path)) found.add(path);
  }
  return [...found];
}

async function put(cache, path) {
  const res = await fetch(path, { cache: "reload", credentials: "omit" });
  if (!isStorable(res)) throw new Error("not storable: " + path);
  await cache.put(path, res.clone());
  return res;
}

async function precache() {
  const cache = await caches.open(CACHE);
  // 1. The page itself. It is the same file for every route (single-page app) and holds no user data.
  const page = await fetch(SHELL_KEY, { cache: "reload", credentials: "omit" });
  if (!page.ok || !(page.headers.get("content-type") || "").includes("text/html")) throw new Error("shell not available");
  await cache.put(SHELL_KEY, page.clone());
  const queue = staticPathsIn(await page.text());
  for (const file of STATIC_FILES) if (!queue.includes(file)) queue.push(file);
  // 2. What the page names must be stored, or the install fails and is retried later.
  const required = new Set(queue);
  const seen = new Set();
  while (queue.length && seen.size < MAX_FILES) {
    const path = queue.shift();
    if (seen.has(path)) continue;
    seen.add(path);
    let res;
    try {
      res = await put(cache, path);
    } catch (e) {
      if (required.has(path)) throw e;
      continue;
    }
    // 3. Lazy page chunks and fonts are named inside the JS and CSS: follow them, best effort.
    if (/\.(js|css)$/.test(path)) for (const next of staticPathsIn(await res.text())) if (!seen.has(next)) queue.push(next);
  }
}

async function activate() {
  for (const name of await caches.keys()) {
    if (name.startsWith(PREFIX) && name !== CACHE) await caches.delete(name);
  }
  await self.clients.claim();
}

async function fromShell(request, path) {
  const cache = await caches.open(CACHE);
  return cache.match(path || request, { ignoreVary: true });
}

async function navigate(request) {
  try {
    const res = await fetch(request);
    if (res.ok && !res.redirected && (res.headers.get("content-type") || "").includes("text/html")) {
      const cache = await caches.open(CACHE);
      await cache.put(SHELL_KEY, res.clone());
    }
    return res;
  } catch (e) {
    const shell = await fromShell(request, SHELL_KEY);
    if (shell) return shell;
    throw e;
  }
}

async function asset(request) {
  const hit = await fromShell(request);
  if (hit) return hit;
  const res = await fetch(request);
  if (isStorable(res)) {
    const cache = await caches.open(CACHE);
    await cache.put(request, res.clone());
  }
  return res;
}

function onFetch(event) {
  const request = event.request;
  if (request.method !== "GET") return; // writes are never intercepted, queued or replayed
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  if (isNeverCached(url.pathname)) return; // no respondWith: straight to the network
  if (request.mode === "navigate") {
    event.respondWith(navigate(request));
  } else if (isStatic(url.pathname)) {
    event.respondWith(asset(request));
  }
}

self.addEventListener("install", (event) => event.waitUntil(precache()));
self.addEventListener("activate", (event) => event.waitUntil(activate()));
self.addEventListener("fetch", onFetch);
self.addEventListener("message", (event) => {
  if (event.data && event.data.type === "SKIP_WAITING") self.skipWaiting();
});
