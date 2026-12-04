import { expect, test } from "@playwright/test";

test("mobile workout preview confirms a synthetic publication and shows each step", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/workouts");
  await page.getByLabel("Nombre").fill("Prueba sintética de intervalos");
  await page.getByLabel("Valor Paso 1").fill("600");
  await page.getByRole("button", { name: "Crear workout" }).click();

  await expect(page.getByRole("heading", { name: "Vista previa" })).toBeVisible();
  await expect(page.getByText(/DTO Garmin construido localmente/)).toBeVisible();
  await page.locator('input[name="calendar_date"]').fill("2026-12-10");
  await page.locator('select[name="device_id"]').selectOption("synthetic-watch-1");
  await page.getByRole("button", { name: "Confirmar simulación local" }).click();
  await expect(page).not.toHaveURL(/operation=/);
  await page.getByRole("checkbox", { name: /Confirmo esta simulación/ }).check();
  await page.getByRole("button", { name: "Confirmar simulación local" }).click();

  await expect(page.getByRole("heading", { name: "Estado: device_requested" })).toBeVisible();
  await expect(page.getByText("uploaded", { exact: true })).toBeVisible();
  await expect(page.getByText("scheduled", { exact: true })).toBeVisible();
  await expect(page.getByText("requested", { exact: true })).toBeVisible();
  await expect(page.getByText(/no representa recepción en un dispositivo físico/)).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy();

  await page.reload();
  await expect(page.getByRole("heading", { name: "Estado: device_requested" })).toBeVisible();
});
