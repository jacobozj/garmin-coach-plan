import { expect, test } from "@playwright/test";

test("potencia FIT sintética se consulta una vez y se muestra sin ubicación", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: /Sincronizar actividades/ }).click();
  await expect(page.getByRole("link", { name: "Ruta de ejemplo" })).toBeVisible({ timeout: 15_000 });
  await page.getByRole("link", { name: "Ruta de ejemplo" }).click();
  await expect(page.getByRole("heading", { name: "Potencia FIT" })).toBeVisible();
  await page.getByRole("button", { name: "Consultar potencia FIT" }).click();
  await expect(page).toHaveURL(/power=loaded#activity-power-title$/, { timeout: 30_000 });
  await expect(page.getByText("Connect IQ (campo configurado)")).toBeVisible();
  await expect(page.getByText("162,5 W")).toBeVisible();
  await expect(page.getByText("4 / 4 (100 %)")).toBeVisible();
  await expect(page.getByRole("img", { name: /Muestras de potencia/ })).toBeVisible();
  await expect(page.getByText(/position_lat|position_long/)).toHaveCount(0);
  await page.getByText(/Metadatos Connect IQ detectados/).click();
  await expect(page.getByText("00000000000000000000000000000001")).toBeVisible();
  await expect(page.getByText("Metadatos y valores sintéticos de demostración; no representan una aplicación real.")).toBeVisible();
  await page.reload();
  await expect(page.getByText("162,5 W")).toBeVisible();
  await expect(page.getByRole("button", { name: "Consultar potencia FIT" })).toHaveCount(0);
  await page.screenshot({ path: "test-results/desktop-power-demo.png" });
  await page.setViewportSize({ width: 375, height: 812 });
  await page.reload();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({ path: "test-results/mobile-power-demo.png" });
});
