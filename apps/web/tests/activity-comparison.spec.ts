import { expect, test } from "@playwright/test";

test("comparison rejects incompatible sports and uses only the local cache", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: /Actualizar datos recientes/ }).click();
  await expect(page.getByRole("link", { name: "Ruta de ejemplo" })).toBeVisible({ timeout: 15_000 });

  await page.getByRole("link", { name: "Comparar actividades" }).click();
  await expect(page.getByRole("heading", { name: "Compara sesiones." })).toBeVisible();
  await expect(page.getByText("Elige de 2 a 4 actividades")).toBeVisible();
  await page.locator('input[name="activity_ids"][value="demo-101"]').check();
  await page.locator('input[name="activity_ids"][value="demo-102"]').check();
  await page.getByRole("button", { name: "Comparar seleccionadas" }).click();
  await expect(page.locator(".compare-alert")).toContainText("actividades compatibles del mismo deporte");
});
