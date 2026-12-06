import { expect, test } from "@playwright/test";

test("dashboard can explicitly sync and display synthetic Garmin health metrics", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  const panel = page.getByRole("region", { name: "Salud y carga de entrenamiento" });
  await expect(panel).toBeVisible();
  await expect(panel.getByText("Aún no hay métricas adicionales guardadas.")).toBeVisible();
  await panel.getByRole("button", { name: /Sincronizar métricas/ }).click();
  await expect(panel.getByRole("status")).toContainText("Sincronización completada", { timeout: 15_000 });
  await expect(panel.getByRole("heading", { name: "Actividad y salud diaria" })).toBeVisible();
  await expect(panel.getByRole("heading", { name: "Estimaciones locales" })).toBeVisible();
  await expect(panel.getByText("Falta configurar FC máxima")).toBeVisible();
  await expect(panel.getByText("dato sintético").first()).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});
