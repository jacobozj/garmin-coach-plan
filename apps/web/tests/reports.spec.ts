import { expect, test } from "@playwright/test";

test("report preview, snapshot and export work without mobile overflow", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto("/reports?period_type=month&reference_date=2024-02-10");
  await expect(page.getByRole("heading", { name: "Reportes" })).toBeVisible();
  await expect(page.getByText("2024-02-01 — 2024-02-29", { exact: false })).toBeVisible();
  await expect(page.getByText(/Cobertura 0%/).first()).toBeVisible();
  await expect(page.getByRole("heading", { name: "Comparación por actividad" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Curva de potencia del periodo" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);

  await page.getByRole("button", { name: "Guardar snapshot inmutable" }).click();
  await expect(page).toHaveURL(/saved=1/);
  const snapshot = page.locator(".report-snapshot-list li").first();
  await expect(snapshot).toContainText("2024-02-01");
  const href = await snapshot.getByRole("link", { name: "CSV" }).getAttribute("href");
  const response = await page.request.get(new URL(href ?? "", page.url()).toString());
  expect(response.ok()).toBe(true);
  expect(await response.text()).toContain("coverage");
});
