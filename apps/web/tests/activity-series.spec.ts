import { expect, test } from "@playwright/test";

test("muestra series FIT solo con datos presentes y conserva estados vacíos", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: /Actualizar datos recientes/ }).click();
  await expect(page.getByRole("link", { name: "Ruta de ejemplo" })).toBeVisible({ timeout: 15_000 });

  await page.goto("/activities/demo-101");
  await expect(page.getByRole("heading", { name: "Series FIT" })).toBeVisible();
  await page.getByRole("button", { name: "Consultar series FIT" }).click();
  await expect(page).toHaveURL(/series=loaded#activity-series-title$/, { timeout: 30_000 });
  await expect(page.getByRole("img", { name: /Frecuencia cardiaca: 2 \/ 3/ })).toBeVisible();
  await expect(page.getByRole("img", { name: /Potencia FIT estándar: 3 \/ 3/ })).toBeVisible();
  await expect(page.getByText(/Sin muestras:.*velocidad recorrida/)).toHaveCount(0);
  await expect(page.locator(".activity-series-results")).not.toContainText("position_lat");
  await page.reload();
  await expect(page.getByRole("button", { name: "Consultar series FIT" })).toHaveCount(0);
  await expect(page.getByRole("img", { name: /Frecuencia cardiaca/ })).toBeVisible();

  await page.setViewportSize({ width: 375, height: 812 });
  await page.reload();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({ path: "test-results/mobile-series-demo.png" });

  await page.goto("/activities/demo-103");
  await page.getByRole("button", { name: "Consultar series FIT" }).click();
  await expect(page).toHaveURL(/series=loaded#activity-series-title$/, { timeout: 30_000 });
  await expect(page.getByRole("img", { name: /Frecuencia cardiaca/ })).toBeVisible();
  await expect(page.getByText(/Sin muestras: cadencia, velocidad, altitud, distancia recorrida, potencia fit estándar/)).toBeVisible();

  await page.goto("/activities/demo-105");
  await page.getByRole("button", { name: "Consultar series FIT" }).click();
  await expect(page).toHaveURL(/series=loaded#activity-series-title$/, { timeout: 30_000 });
  await expect(page.getByText("El FIT no contiene muestras de las métricas estándar reconocidas.")).toBeVisible();
});
