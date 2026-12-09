/**
 * FR-ESS-008: PeopleOS is an installable web app. It is not a native app and it does not work
 * offline: there is no service worker, so no signed-in API answer is ever stored by the app.
 */
import { existsSync, readFileSync, readdirSync } from "node:fs";
import { join, resolve } from "node:path";
import { describe, expect, it } from "vitest";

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

describe("no offline cache", () => {
  it("ships no service worker and registers none", () => {
    const publicFiles = readdirSync(join(ROOT, "public"));
    expect(publicFiles.filter((f) => /^(sw|service-worker|workbox).*\.js$/i.test(f))).toEqual([]);
    const source = [read("src/main.tsx"), read("index.html")].join("\n");
    expect(source).not.toMatch(/serviceWorker/);
  });
});
