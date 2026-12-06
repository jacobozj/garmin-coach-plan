import { expect, test } from "@playwright/test";

test("registra, corrige y elimina una ejecución manual de fuerza", async ({ page }) => {
  await page.goto("/executions");
  await expect(page.getByRole("heading", { name: "Lo que sí hiciste." })).toBeVisible();
  await page.getByLabel("Nombre de sesión").first().fill("Fuerza torso demo");
  await page.getByLabel("Nombre", { exact: true }).first().fill("Press banca");
  await page.getByLabel("Repeticiones").first().fill("8");
  await page.getByLabel("Carga (kg)").first().fill("40");
  await page.getByRole("button", { name: "Añadir serie" }).click();
  await page.getByLabel("Repeticiones").nth(1).fill("6");
  await page.getByLabel("Carga (kg)").nth(1).fill("42.5");
  await page.getByRole("button", { name: "Añadir ejercicio" }).click();
  await page.getByLabel("Nombre", { exact: true }).nth(1).fill("Plancha");
  await page.getByRole("button", { name: "Guardar ejecución" }).click();

  await expect(page).toHaveURL(/saved=1/);
  const card = page.locator(".execution-card").filter({ hasText: "Fuerza torso demo" });
  await expect(card.getByText("Press banca")).toBeVisible();
  await expect(card.getByText(/8 rep · 40 kg/)).toBeVisible();
  await expect(card.getByText("Plancha")).toBeVisible();

  await card.getByText("Corregir registro").click();
  const editor = card.locator(".execution-edit");
  await editor.getByLabel("Nombre de sesión").fill("Fuerza torso corregida");
  await editor.getByRole("button", { name: "Guardar cambios" }).click();
  await expect(page).toHaveURL(/saved=1/);
  const updated = page.locator(".execution-card").filter({ hasText: "Fuerza torso corregida" });
  await expect(updated).toBeVisible();
  await updated.getByText("Corregir registro").click();
  await updated.getByRole("button", { name: "Eliminar registro" }).click();
  await expect(page).toHaveURL(/deleted=1/);
  await expect(page.getByText("Aún no hay ejecuciones manuales")).toBeVisible();
});

test("permite registrar movilidad con duración opcional", async ({ page }) => {
  await page.goto("/executions");
  await page.getByLabel("Nombre de sesión").first().fill("Movilidad demo");
  await page.getByLabel("Disciplina").first().selectOption("mobility");
  await page.getByLabel("Nombre", { exact: true }).first().fill("Flexor de cadera");
  await page.getByLabel("Duración (s)").fill("60");
  await page.getByLabel("Región corporal opcional").fill("Cadera");
  await page.getByRole("button", { name: "Guardar ejecución" }).click();
  await expect(page).toHaveURL(/saved=1/);
  const card = page.locator(".execution-card").filter({ hasText: "Movilidad demo" });
  await expect(card.getByText("Flexor de cadera")).toBeVisible();
  await expect(card.getByText("60 s · Cadera")).toBeVisible();
});
