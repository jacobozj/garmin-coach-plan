import { expect, test } from "@playwright/test";

test("guarda perfil, disponibilidad y zonas sin escribir en Garmin", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("link", { name: "Perfil", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Define el terreno antes del plan." })).toBeVisible();

  await page.getByLabel("Nombre visible").fill("Atleta demo");
  await page.getByLabel("Objetivo").fill("Preparar una salida larga de ruta");
  await page.getByLabel("Minutos").first().fill("60");
  await page.getByRole("group", { name: "Lunes" }).getByText("Running").click();
  await page.getByRole("button", { name: "Añadir zona" }).click();
  await page.getByLabel("Nombre", { exact: true }).fill("Z1");
  await page.getByLabel("Mínimo").fill("100");
  await page.getByLabel("Máximo").fill("120");
  await page.getByRole("button", { name: "Guardar perfil" }).click();

  await expect(page).toHaveURL(/saved=1/);
  await expect(page.getByRole("status")).toContainText("Perfil guardado");
  await expect(page.getByLabel("Nombre visible")).toHaveValue("Atleta demo");
  await expect(page.getByLabel("Nombre", { exact: true })).toHaveValue("Z1");

  await page.setViewportSize({ width: 375, height: 800 });
  await expect(page.locator("body").evaluate((element) => element.scrollWidth <= element.clientWidth)).resolves.toBe(true);
});
