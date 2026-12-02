import { expect, test, type Page } from "@playwright/test";

async function activateServiceWorker(page: Page) {
  await page.goto("/");
  await page.evaluate(() => navigator.serviceWorker.ready);
  await page.reload();
  await expect.poll(() => page.evaluate(() => Boolean(navigator.serviceWorker.controller))).toBe(true);
}

test("manifest and public icons describe the installable shell", async ({ page, request }) => {
  await page.goto("/");
  const manifestHref = await page.locator('link[rel="manifest"]').getAttribute("href");
  expect(manifestHref).toBe("/manifest.webmanifest");

  const response = await request.get(manifestHref!);
  expect(response.ok()).toBeTruthy();
  const manifest = await response.json();
  expect(manifest).toMatchObject({
    name: "Garmin Coach",
    start_url: "/",
    display: "standalone",
    theme_color: "#183747",
  });
  expect(manifest.icons).toEqual(expect.arrayContaining([
    expect.objectContaining({ src: "/icon-192.png", sizes: "192x192", purpose: "any" }),
    expect.objectContaining({ src: "/icon-512.png", sizes: "512x512", purpose: "any" }),
  ]));
  for (const icon of manifest.icons) {
    expect((await request.get(icon.src)).ok()).toBeTruthy();
  }
});

test("service worker caches only the public offline shell", async ({ page }) => {
  await activateServiceWorker(page);
  const cacheState = await page.evaluate(async () => {
    const keys = await caches.keys();
    const entries = (await Promise.all(keys.map(async (key) => {
      const cache = await caches.open(key);
      return Promise.all((await cache.keys()).map((request) => new URL(request.url).pathname));
    }))).flat().sort();
    return { keys, entries };
  });
  expect(cacheState.keys).toEqual(["garmin-coach-shell-v1"]);
  expect(cacheState.entries).toEqual(["/icon.svg", "/offline.html"]);
  expect(cacheState.entries.some((path) => path.startsWith("/api/") || path.startsWith("/activities/"))).toBeFalsy();
});

test("service worker update removes only obsolete app caches", async ({ page }) => {
  await activateServiceWorker(page);
  const keys = await page.evaluate(async () => {
    await caches.open("garmin-coach-shell-v0");
    await caches.open("unrelated-origin-cache");
    const registration = await navigator.serviceWorker.register("/sw.js?e2e-update=1");
    const worker = registration.installing ?? registration.waiting ?? registration.active;
    if (worker && worker.state !== "activated") {
      await new Promise<void>((resolve) => worker.addEventListener("statechange", () => {
        if (worker.state === "activated") resolve();
      }));
    }
    const result = (await caches.keys()).sort();
    await caches.delete("unrelated-origin-cache");
    return result;
  });
  expect(keys).toEqual(["garmin-coach-shell-v1", "unrelated-origin-cache"]);
});

test("offline navigation reveals the explicit privacy-safe fallback", async ({ page, context }) => {
  await activateServiceWorker(page);
  await context.setOffline(true);
  await page.goto("/activities/demo-offline");
  await expect(page.getByRole("heading", { name: "Sin conexión" })).toBeVisible();
  await expect(page.getByText("No se guardan datos deportivos privados en este dispositivo.")).toBeVisible();
});
