import { expect, test } from "@playwright/test";

const templates = [
  ["road_endurance", "road_cycling"],
  ["mountain_endurance", "mountain_biking"],
  ["running_intervals", "running"],
  ["strength_basics", "strength"],
  ["mobility_flow", "mobility"],
] as const;

test("crea copias editables desde plantillas de las cinco disciplinas", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto("/workouts");
  await expect(page.getByRole("heading", { name: "Crear desde plantilla" })).toBeVisible();

  for (const [templateId, sport] of templates) {
    await page.locator('select[name="template_id"]').selectOption(templateId);
    await page.getByRole("button", { name: "Crear copia y revisar" }).click();
    await expect(page).toHaveURL(/workout=.*created=1/);
    await expect(page.getByRole("status")).toContainText("Plantilla copiada a tu biblioteca");
    await expect(page.locator('select[name="sport"]')).toHaveValue(sport);
    await expect(page.getByRole("heading", { name: "Vista previa" })).toBeVisible();
    await expect(page.getByText("Estructura válida", { exact: true })).toBeVisible();
    await expect(page.getByText("Ninguno", { exact: true })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  }
});
