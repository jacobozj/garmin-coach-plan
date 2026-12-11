import { expect, test } from "@playwright/test";

const disciplines = [
  ["road_biking", "Ruta de ejemplo"],
  ["mountain_biking", "MTB de ejemplo"],
  ["running", "Carrera de ejemplo"],
  ["strength_training", "Fuerza de ejemplo"],
  ["stretching", "Movilidad de ejemplo"],
] as const;

test.describe.serial("recorrido demo de fase 2", () => {
  test("sincroniza, filtra cinco disciplinas y carga detalle y vueltas", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByText("Datos de demostración")).toBeVisible();
    await page.getByRole("button", { name: /Actualizar datos recientes/ }).click();
    await expect(page).toHaveURL(/sync=/);
    await expect(page.getByRole("link", { name: "Ruta de ejemplo" })).toBeVisible({ timeout: 15_000 });

    for (const [sport, name] of disciplines) {
      await page.goto(`/?sport=${sport}#history-title`);
      await expect(page.getByRole("link", { name })).toBeVisible();
      await expect(page.locator(".activity-row")).toHaveCount(1);
    }

    await page.goto("/?sport=road_biking#history-title");
    await page.getByRole("link", { name: "Ruta de ejemplo" }).click();
    await expect(page.getByRole("heading", { name: "Ruta de ejemplo" })).toBeVisible();
    await page.getByRole("button", { name: "Cargar detalle" }).click();
    await expect(page.getByText("Detalle sintético de demostración")).toBeVisible();
    await page.getByRole("button", { name: "Cargar vueltas" }).click();
    await expect(page).toHaveURL(/splits=loaded#activity-splits-title$/, { timeout: 15_000 });
    await expect(page.getByRole("heading", { name: "Vuelta 1" })).toBeVisible({ timeout: 15_000 });
    await expect(page.getByRole("heading", { name: "Vuelta 2" })).toBeVisible();
    await page.screenshot({ path: "test-results/desktop-detail.png" });
  });

  test("muestra ejecuciones manuales aunque no haya actividades Garmin en el período", async ({ page }) => {
    const created = await page.request.post("http://127.0.0.1:8013/api/executions", {
      data: {
        local_date: "2027-01-01", sport: "strength", title: "Fuerza manual E2E",
        exercises: [{ ordinal: 0, name: "Flexión", sets: [{ repetitions: 10, load_kg: 0 }] }],
      },
    });
    expect(created.ok()).toBe(true);
    const payload = await created.json();
    await page.goto("/");
    const overview = page.getByRole("region", { name: "Tu actividad por deporte" });
    await expect(overview.getByText("Aún no hay actividades ni ejecuciones manuales en este período.")).toHaveCount(0);
    const strength = overview.locator(".overview-sport").filter({ has: page.getByRole("heading", { name: "Fuerza" }) });
    await expect(strength.getByText("0 actividades", { exact: true })).toBeVisible();
    await expect(strength.getByText("1 sesiones", { exact: false })).toBeVisible();
    await expect(strength.getByText("0 kg·rep", { exact: false })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    const deleted = await page.request.delete(`http://127.0.0.1:8013/api/executions/${payload.execution.id}`);
    expect(deleted.ok()).toBe(true);
  });

  test("resume cinco deportes con cobertura explícita en escritorio y móvil", async ({ page }) => {
    await page.goto("/");
    const overview = page.getByRole("region", { name: "Tu actividad por deporte" });
    await expect(overview.locator(".overview-sport")).toHaveCount(5);
    const strength = overview.locator(".overview-sport").filter({ has: page.getByRole("heading", { name: "Fuerza" }) });
    await expect(strength.getByText(/Cobertura 1\/1 · 100%/)).toBeVisible();
    await expect(strength.getByText("Distancia registrada")).toHaveCount(0);
    await overview.screenshot({ path: "test-results/desktop-overview.png" });

    await page.setViewportSize({ width: 375, height: 812 });
    await page.goto("/");
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await expect(overview.locator(".overview-sport")).toHaveCount(5);
    await page.evaluate(() => (document.activeElement as HTMLElement)?.blur());
    await overview.screenshot({ path: "test-results/mobile-overview.png" });
    await overview.getByRole("link", { name: "Ver actividades de MTB" }).click();
    await expect(page).toHaveURL(/sport=mountain_biking/);
    await expect(page.getByRole("link", { name: "MTB de ejemplo" })).toBeVisible();
  });

  test("muestra métricas ausentes y estados vacío y error", async ({ page }) => {
    await page.goto("/activities/demo-105");
    await expect(page.getByText("Estiramientos")).toBeVisible();
    await expect(page.getByText("20 min")).toBeVisible();
    await expect(page.getByText("Sin datos")).toHaveCount(5);

    await page.goto("/?search=actividad-inexistente#history-title");
    await expect(page.getByRole("heading", { name: "No hay actividades con esos filtros" })).toBeVisible();

    await page.goto("/?error=sync");
    await expect(page.getByText("No se pudo iniciar la sincronización. Comprueba que la API esté disponible.")).toBeVisible();
  });

  test("admite teclado y no desborda en móvil", async ({ page }) => {
    await page.goto("/");
    await page.keyboard.press("Tab");
    await expect(page.getByRole("link", { name: "Saltar al contenido" })).toBeFocused();
    await page.keyboard.press("Tab");
    const plan = page.getByRole("link", { name: "Plan", exact: true });
    await expect(plan).toBeFocused();
    expect(await plan.evaluate((element) => getComputedStyle(element).outlineWidth)).not.toBe("0px");
    await page.keyboard.press("Tab");
    const workouts = page.getByRole("link", { name: "Workouts", exact: true });
    await expect(workouts).toBeFocused();
    await page.keyboard.press("Tab");
    const executions = page.getByRole("link", { name: "Ejecuciones", exact: true });
    await expect(executions).toBeFocused();
    expect(await executions.evaluate((element) => getComputedStyle(element).outlineWidth)).not.toBe("0px");
    await page.keyboard.press("Tab");
    const reports = page.getByRole("link", { name: "Reportes", exact: true });
    await expect(reports).toBeFocused();
    expect(await reports.evaluate((element) => getComputedStyle(element).outlineWidth)).not.toBe("0px");
    await page.keyboard.press("Tab");
    await expect(page.getByRole("link", { name: "Perfil", exact: true })).toBeFocused();
    await page.keyboard.press("Tab");
    const sync = page.getByRole("button", { name: /Actualizar datos recientes/ });
    await expect(sync).toBeFocused();
    expect(await sync.evaluate((element) => getComputedStyle(element).outlineWidth)).not.toBe("0px");

    await page.setViewportSize({ width: 375, height: 812 });
    await page.goto("/");
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await page.getByRole("link", { name: "Ruta de ejemplo" }).click();
    await expect(page).toHaveURL(/\/activities\/demo-101$/);
    await expect(page.getByRole("heading", { level: 1, name: "Ruta de ejemplo" })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await page.screenshot({ path: "test-results/mobile-detail.png" });
  });
});
