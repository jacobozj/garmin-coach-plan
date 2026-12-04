import { expect, test } from "@playwright/test";

test("edita pasos repetidos y metadatos de fuerza sin tocar JSON", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto("/workouts");
  await page.locator('select[name="template_id"]').selectOption("running_intervals");
  await page.getByRole("button", { name: "Crear copia y revisar" }).click();
  await expect(page).toHaveURL(/workout=.*created=1/);

  const sport = page.locator('select[name="sport"]');
  await page.getByLabel("Nombre").press("Tab");
  await expect(sport).toBeFocused();
  await page.getByLabel("Repeticiones Paso 2").fill("5");
  await page.getByRole("button", { name: "Mover Paso 2.2 arriba" }).click();
  await page.getByRole("button", { name: "Añadir paso", exact: true }).click();
  await expect(page.getByLabel("Valor Paso 4")).toHaveValue("");
  await page.getByLabel("Valor Paso 4").fill("300");
  await page.getByLabel("Objetivo Paso 4").selectOption("pace_seconds_per_km");
  await page.getByRole("button", { name: "Guardar revisión" }).click();
  expect(await page.getByLabel("Objetivo mínimo Paso 4").evaluate((input: HTMLInputElement) => input.validity.valid)).toBe(false);
  await expect(page).toHaveURL(/workout=.*created=1/);
  await page.getByLabel("Objetivo mínimo Paso 4").fill("330");
  await page.getByLabel("Objetivo máximo Paso 4").fill("360");
  await page.getByRole("button", { name: "Guardar revisión" }).click();

  await expect(page.getByRole("status")).toContainText("Workout guardado");
  await expect(page.getByText("Estructura válida", { exact: true })).toBeVisible();
  const runningId = new URL(page.url()).searchParams.get("workout");
  const runningResponse = await page.request.get(`http://127.0.0.1:8013/api/workouts/${runningId}`);
  const running = (await runningResponse.json()).workout;
  expect(running.steps[1].repeat_count).toBe(5);
  expect(running.steps[1].steps.map((step: { kind: string }) => step.kind)).toEqual(["recovery", "interval"]);
  expect(running.steps[3].duration_value).toBe(300);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);

  await page.goto("/workouts");
  await page.locator('select[name="template_id"]').selectOption("strength_basics");
  await page.getByRole("button", { name: "Crear copia y revisar" }).click();
  await expect(page).toHaveURL(/workout=.*created=1/);
  await page.getByLabel("Valor Paso 1").fill("10");
  await page.getByLabel("Categoría Paso 1").fill("DEADLIFT");
  await page.getByLabel("Ejercicio Paso 1").fill("ROMANIAN_DEADLIFT");
  await page.getByRole("button", { name: "Guardar revisión" }).click();
  await expect(page.getByRole("status")).toContainText("Workout guardado");
  await expect(page.getByText("Estructura válida", { exact: true })).toBeVisible();

  const strengthId = new URL(page.url()).searchParams.get("workout");
  const strengthResponse = await page.request.get(`http://127.0.0.1:8013/api/workouts/${strengthId}`);
  const strength = (await strengthResponse.json()).workout;
  expect(strength.steps[0]).toMatchObject({ duration_value: 10, category: "DEADLIFT", exercise_name: "ROMANIAN_DEADLIFT" });
});
