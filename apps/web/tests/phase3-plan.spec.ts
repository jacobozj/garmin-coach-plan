import { expect, test } from "@playwright/test";

test("crea un plan y mueve una sesión conservando revisión local", async ({ page }) => {
  const workoutResponse = await page.request.post("http://127.0.0.1:8013/api/workouts", {
    data: { name: "Rodaje estructurado", sport: "running", steps: [
      { kind: "warmup", duration_type: "seconds", duration_value: 600 },
    ] },
  });
  expect(workoutResponse.status()).toBe(201);
  const workout = (await workoutResponse.json()).workout;

  await page.goto("/plan?start=2026-12-07");
  await expect(page.getByRole("heading", { name: "Crea tu primer plan local" })).toBeVisible();
  await page.getByLabel("Nombre", { exact: true }).fill("Base multideportiva");
  await page.getByLabel("Objetivo").fill("Distribuir ruta, running y fuerza");
  await page.getByLabel("Inicio").fill("2026-12-01");
  await page.getByLabel("Final").fill("2026-12-31");
  await page.getByRole("button", { name: "Crear plan" }).click();
  await expect(page.getByRole("status")).toContainText("Plan creado");

  await expect(page.getByRole("heading", { name: "Revisión semanal" })).toBeVisible();
  await page.getByRole("button", { name: "Preparar revisión de esta semana" }).click();
  await expect(page.getByRole("status")).toContainText("Revisión preparada");
  await expect(page.locator(".plan-review-item")).toContainText("Faltan datos");
  await expect(page.locator(".plan-review-item")).toContainText("objetivo");

  const monday = page.locator(".calendar-day").first();
  await monday.getByText("Añadir sesión").click();
  await monday.getByLabel("Título").fill("Rodaje controlado");
  await monday.locator('select[name="sport"]').selectOption("running");
  await monday.getByLabel("Duración en minutos").fill("50");
  await monday.getByLabel("Workout estructurado").selectOption(workout.id);
  await monday.getByRole("button", { name: "Guardar sesión" }).click();
  await expect(page.getByRole("status")).toContainText("Sesión guardada");
  await expect(page.getByRole("heading", { name: "Rodaje controlado" })).toBeVisible();

  const session = page.locator(".planned-session").filter({ hasText: "Rodaje controlado" });
  await page.setViewportSize({ width: 375, height: 800 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await session.getByRole("link", { name: /Abrir workout y preview: Rodaje estructurado/ }).click();
  await expect(page).toHaveURL(new RegExp(`/workouts\\?workout=${workout.id}`));
  await expect(page.getByRole("heading", { name: "Vista previa" })).toBeVisible();
  await page.goBack();
  const currentSession = page.locator(".planned-session").filter({ hasText: "Rodaje controlado" });
  await currentSession.getByText("Editar sesión").click();
  await currentSession.getByLabel("Fecha").fill("2026-12-08");
  await currentSession.getByLabel("Estado").selectOption("postponed");
  await currentSession.getByLabel("Notas").fill("Movida manualmente por disponibilidad");
  await currentSession.getByRole("button", { name: "Guardar cambios" }).click();
  await expect(page.getByRole("status")).toContainText("revisión registrada");
  await expect(page.locator(".planned-session").filter({ hasText: "Rodaje controlado" })).toContainText("revisión 2");
  await expect(page.locator(".planned-session").filter({ hasText: "Rodaje controlado" })).toContainText("Pospuesta");

  await page.setViewportSize({ width: 375, height: 800 });
  await expect(page.locator("body").evaluate((element) => element.scrollWidth <= element.clientWidth)).resolves.toBe(true);
});
