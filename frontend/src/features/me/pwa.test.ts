/**
 * FR-ESS-008 and PDF 1.2.5 (web and mobile portals): PeopleOS is an installable web app whose
 * service worker keeps the APP SHELL only. It is not a native app, and it is not an offline data
 * mode: no signed-in API answer is ever stored by the app, and nothing is written offline.
 * The worker (public/sw.js) is run here in a small fake browser, so these tests check what it
 * does with each kind of request, not what its source looks like.
 */
import { existsSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { describe, expect, it, vi } from "vitest";

const ROOT = resolve(__dirname, "../../..");
const read = (p: string) => readFileSync(join(ROOT, p), "utf8");
const manifest = JSON.parse(read("public/manifest.webmanifest")) as {
  name: string;
  short_name: string;
  display: string;
  start_url: string;
  theme_color: string;
  background_color: string;
  icons: { src: string; sizes: string; type: string; purpose?: string }[];
};
const token = (name: string) => new RegExp(`--${name}:\\s*(#[0-9a-fA-F]{6})`).exec(read("src/styles/tokens.css"))?.[1]?.toLowerCase();

describe("web app manifest", () => {
  it("names the app and opens it without browser chrome", () => {
    expect(manifest.name).toBe("PeopleOS");
    expect(manifest.short_name).toBe("PeopleOS");
    expect(manifest.display).toBe("standalone");
    expect(manifest.start_url).toBe("/");
  });

  it("takes its colours from the design tokens", () => {
    expect(manifest.theme_color).toBe(token("color-rail"));
    expect(manifest.background_color).toBe(token("color-paper"));
  });

  it("points only at icon files that exist in public/", () => {
    expect(manifest.icons.length).toBeGreaterThan(0);
    for (const icon of manifest.icons) expect(existsSync(join(ROOT, "public", icon.src)), icon.src).toBe(true);
    const png = manifest.icons.filter((i) => i.type === "image/png");
    expect(png.map((i) => i.sizes)).toEqual(expect.arrayContaining(["192x192", "512x512"]));
    expect(png.some((i) => i.purpose === "maskable")).toBe(true);
  });
});

describe("index.html", () => {
  const html = read("index.html");
  it("links the manifest and sets the theme colour", () => {
    expect(html).toContain('<link rel="manifest" href="/manifest.webmanifest" />');
    expect(html).toContain(`<meta name="theme-color" content="${manifest.theme_color}" />`);
  });
});

// ---- the service worker, run in a fake browser ------------------------------------------------

type FakeResponse = {
  ok: boolean;
  status: number;
  type: string;
  redirected: boolean;
  headers: { get: (n: string) => string | null };
  clone: () => FakeResponse;
  text: () => Promise<string>;
};
const reply = (body: string, type: string, extra: Record<string, string> = {}, status = 200): FakeResponse => {
  const headers: Record<string, string> = { "content-type": type, ...extra };
  const r: FakeResponse = {
    ok: status >= 200 && status < 300,
    status,
    type: "basic",
    redirected: false,
    headers: { get: (n) => headers[n.toLowerCase()] ?? null },
    clone: () => r,
    text: async () => body,
  };
  return r;
};

type Key = string | { url: string };
const keyOf = (k: Key) => (typeof k === "string" ? k : new URL(k.url).pathname);

/** Loads public/sw.js against a fake `self`, `caches` and `fetch`. `network` maps a path to its answer; a path that is missing is offline. */
function worker(network: Record<string, FakeResponse | undefined>, existing: Record<string, string[]> = {}) {
  const listeners: Record<string, (e: unknown) => void> = {};
  const stores = new Map<string, Map<string, FakeResponse>>(
    Object.entries(existing).map(([n, ks]) => [n, new Map(ks.map((k) => [k, reply("old", "text/css")]))]),
  );
  const caches = {
    open: async (name: string) => {
      if (!stores.has(name)) stores.set(name, new Map());
      const s = stores.get(name)!;
      return {
        put: async (k: Key, r: FakeResponse) => void s.set(keyOf(k), r),
        match: async (k: Key) => s.get(keyOf(k)),
      };
    },
    keys: async () => [...stores.keys()],
    delete: async (n: string) => stores.delete(n),
  };
  const fetched: string[] = [];
  const fakeFetch = async (input: Key) => {
    const path = keyOf(input);
    fetched.push(path);
    const r = network[path];
    if (!r) throw new TypeError("Failed to fetch");
    return r;
  };
  const self = {
    location: { origin: "https://app.test" },
    clients: { claim: vi.fn(async () => undefined) },
    skipWaiting: vi.fn(),
    addEventListener: (t: string, f: (e: unknown) => void) => void (listeners[t] = f),
  };
  new Function("self", "caches", "fetch", "URL", read("public/sw.js"))(self, caches, fakeFetch, URL);
  const lifecycle = async (type: "install" | "activate") => {
    const waits: Promise<unknown>[] = [];
    listeners[type]!({ waitUntil: (p: Promise<unknown>) => waits.push(p) });
    await Promise.all(waits);
  };
  /** What the worker answers for a request, or undefined when it leaves the request to the browser. */
  const request = (path: string, init: { method?: string; mode?: string; origin?: string } = {}) => {
    let answered: Promise<FakeResponse> | undefined;
    const event = {
      request: { method: init.method ?? "GET", mode: init.mode ?? "no-cors", url: (init.origin ?? "https://app.test") + path },
      respondWith: (p: Promise<FakeResponse>) => void (answered = p),
    };
    listeners["fetch"]!(event);
    return answered;
  };
  const stored = (name?: string) => {
    const use = name ?? [...stores.keys()].find((k) => k.startsWith("peopleos-shell-")) ?? "";
    return [...(stores.get(use) ?? new Map()).keys()];
  };
  return { lifecycle, request, stored, stores, fetched, self, listeners };
}

const PAGE =
  '<link rel="icon" href="/favicon.svg"><link rel="manifest" href="/manifest.webmanifest"><link rel="apple-touch-icon" href="/brand/icon-192.png">' +
  '<script type="module" src="/assets/index-abc.js"></script><link rel="stylesheet" href="/assets/index-abc.css">';
const shellNetwork = (): Record<string, FakeResponse | undefined> => ({
  "/": reply(PAGE, "text/html"),
  "/favicon.svg": reply("<svg/>", "image/svg+xml"),
  "/manifest.webmanifest": reply("{}", "application/manifest+json"),
  "/brand/icon-192.png": reply("png", "image/png"),
  "/assets/index-abc.js": reply('const deps=["assets/Page-def.js","assets/Page-def.css"];', "text/javascript"),
  "/assets/index-abc.css": reply("@font-face{src:url(/assets/font-1.woff2) format('woff2'),url(/assets/font-1.woff) format('woff')}", "text/css"),
  "/assets/Page-def.js": reply("export{}", "text/javascript"),
  "/assets/Page-def.css": reply("a{}", "text/css"),
  "/assets/font-1.woff2": reply("font", "font/woff2"),
});

describe("service worker: what it keeps", () => {
  it("stores the page, the manifest, the icons, lazy chunks and fonts at install, and nothing from /api/", async () => {
    const w = worker(shellNetwork());
    await w.lifecycle("install");
    expect(w.stored().sort()).toEqual(
      [
        "/",
        "/assets/Page-def.css",
        "/assets/Page-def.js",
        "/assets/font-1.woff2",
        "/assets/index-abc.css",
        "/assets/index-abc.js",
        "/brand/icon-192.png",
        "/favicon.svg",
        "/manifest.webmanifest",
      ].sort(),
    );
    expect(w.fetched.filter((p) => p.startsWith("/api"))).toEqual([]);
  });

  it("names its cache after the build: vite.config.ts stamps the placeholder, and every cache has the prefix", async () => {
    expect(read("public/sw.js")).toContain('const BUILD = "__BUILD_ID__"');
    expect(read("vite.config.ts")).toContain("__BUILD_ID__");
    const w = worker(shellNetwork());
    await w.lifecycle("install");
    expect([...w.stores.keys()]).toEqual(["peopleos-shell-__BUILD_ID__"]);
  });

  it("deletes the caches of older builds when it activates, and leaves other names alone", async () => {
    const w = worker(shellNetwork(), { "peopleos-shell-old": ["/"], "another-app": ["/x"] });
    await w.lifecycle("activate");
    expect([...w.stores.keys()]).toEqual(["another-app"]);
    expect(w.self.clients.claim).toHaveBeenCalled();
  });

  it("serves a stored asset without the network, and stores a new one the first time", async () => {
    const w = worker({ ...shellNetwork(), "/assets/late-1.js": reply("x", "text/javascript") });
    await w.lifecycle("install");
    const before = w.fetched.length;
    await w.request("/assets/index-abc.js");
    expect(w.fetched.length).toBe(before);
    await w.request("/assets/late-1.js");
    expect(w.stored()).toContain("/assets/late-1.js");
  });

  it("opens the stored page when a navigation fails (offline), for any route", async () => {
    const net = shellNetwork();
    const w = worker(net);
    await w.lifecycle("install");
    for (const p of Object.keys(net)) delete net[p]; // the network is gone
    const res = await w.request("/me/profile", { mode: "navigate" });
    expect((await res!).headers.get("content-type")).toBe("text/html");
  });
});

describe("service worker: what it never touches or stores", () => {
  it("lets /api/ and /health go straight to the network: the worker gives no answer", async () => {
    const w = worker(shellNetwork());
    await w.lifecycle("install");
    for (const path of ["/api/v1/me", "/api/v1/directory/employees?limit=5", "/api/", "/health/ready"]) {
      expect(w.request(path), path).toBeUndefined();
      expect(w.request(path, { mode: "navigate" }), `${path} as a page`).toBeUndefined();
    }
  });

  it("never holds an API answer in any cache", async () => {
    const w = worker({ ...shellNetwork(), "/api/v1/me": reply('{"name":"x"}', "application/json") });
    await w.lifecycle("install");
    w.request("/api/v1/me");
    for (const name of w.stores.keys()) expect(w.stored(name).filter((k) => k.startsWith("/api"))).toEqual([]);
  });

  it("does not touch writes, other origins or paths outside the shell", async () => {
    const w = worker(shellNetwork());
    await w.lifecycle("install");
    expect(w.request("/assets/index-abc.js", { method: "POST" })).toBeUndefined();
    expect(w.request("/me/leave", { method: "PUT" })).toBeUndefined();
    expect(w.request("/assets/index-abc.js", { origin: "https://elsewhere.test" })).toBeUndefined();
    expect(w.request("/documents/payslip.pdf")).toBeUndefined();
  });

  it("refuses to store JSON, the single-page fallback for a missing file, errors and no-store answers", async () => {
    const w = worker({
      ...shellNetwork(),
      "/assets/data.js": reply("{}", "application/json"),
      "/assets/missing.js": reply(PAGE, "text/html"),
      "/assets/broken.js": reply("oops", "text/plain", {}, 500),
      "/assets/secret.js": reply("x", "text/javascript", { "cache-control": "no-store" }),
      "/assets/mine.js": reply("x", "text/javascript", { "cache-control": "private, max-age=60" }),
    });
    await w.lifecycle("install");
    for (const p of ["/assets/data.js", "/assets/missing.js", "/assets/broken.js", "/assets/secret.js", "/assets/mine.js"]) await w.request(p);
    expect(w.stored().filter((k) => /data|missing|broken|secret|mine/.test(k))).toEqual([]);
  });

  it("takes over only on the person's choice: no skipWaiting at install, only on the message", async () => {
    const w = worker(shellNetwork());
    await w.lifecycle("install");
    expect(w.self.skipWaiting).not.toHaveBeenCalled();
    w.listeners["message"]!({ data: { type: "SKIP_WAITING" } });
    expect(w.self.skipWaiting).toHaveBeenCalledTimes(1);
  });
});

describe("registration", () => {
  it("is a single call in main.tsx, and index.html registers nothing", () => {
    expect(read("src/main.tsx")).toMatch(/registerServiceWorker\(\)/);
    expect(read("index.html")).not.toMatch(/serviceWorker/);
    expect(read("src/main.tsx")).not.toMatch(/navigator\.serviceWorker\.register/);
  });

  it("registers in the production build only: the test (dev) run registers nothing", async () => {
    const register = vi.fn(() => Promise.resolve({ addEventListener: vi.fn(), waiting: null }));
    Object.defineProperty(navigator, "serviceWorker", {
      value: { register, controller: null, addEventListener: vi.fn() },
      configurable: true,
    });
    const { registerServiceWorker } = await import("../../app/pwa");
    registerServiceWorker();
    expect(register).not.toHaveBeenCalled();
    vi.stubEnv("PROD", true);
    registerServiceWorker();
    expect(register).toHaveBeenCalledWith("/sw.js", expect.objectContaining({ scope: "/" }));
    vi.unstubAllEnvs();
  });
});
