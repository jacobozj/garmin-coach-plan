import { expect, test } from "@playwright/test";

test("crea un plan y mueve una sesión conservando revisión local", async ({ page }) => {
  await page.goto("/plan?start=2026-12-07");
  await expect(page.getByRole("heading", { name: "Crea tu primer plan local" })).toBeVisible();
  await page.getByLabel("Nombre", { exact: true }).fill("Base multideportiva");
  await page.getByLabel("Objetivo").fill("Distribuir ruta, running y fuerza");
  await page.getByLabel("Inicio").fill("2026-12-01");
  await page.getByLabel("Final").fill("2026-12-31");
  await page.getByRole("button", { name: "Crear plan" }).click();
  await expect(page.getByRole("status")).toContainText("Plan creado");

  const monday = page.locator(".calendar-day").first();
  await monday.getByText("Añadir sesión").click();
  await monday.getByLabel("Título").fill("Rodaje controlado");
  await monday.getByLabel("Disciplina").selectOption("running");
  await monday.getByLabel("Duración en minutos").fill("50");
  await monday.getByRole("button", { name: "Guardar sesión" }).click();
  await expect(page.getByRole("status")).toContainText("Sesión guardada");
  await expect(page.getByRole("heading", { name: "Rodaje controlado" })).toBeVisible();

  const session = page.locator(".planned-session").filter({ hasText: "Rodaje controlado" });
  await session.getByText("Editar sesión").click();
  await session.getByLabel("Fecha").fill("2026-12-08");
  await session.getByLabel("Estado").selectOption("postponed");
  await session.getByLabel("Notas").fill("Movida manualmente por disponibilidad");
  await session.getByRole("button", { name: "Guardar cambios" }).click();
  await expect(page.getByRole("status")).toContainText("revisión registrada");
  await expect(page.locator(".planned-session").filter({ hasText: "Rodaje controlado" })).toContainText("revisión 2");
  await expect(page.locator(".planned-session").filter({ hasText: "Rodaje controlado" })).toContainText("Pospuesta");

  await page.setViewportSize({ width: 375, height: 800 });
  await expect(page.locator("body").evaluate((element) => element.scrollWidth <= element.clientWidth)).resolves.toBe(true);
});
