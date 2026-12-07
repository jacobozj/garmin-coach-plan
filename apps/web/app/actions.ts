"use server";

import { redirect } from "next/navigation";
import { createHash } from "node:crypto";
import { apiFetch, type AthleteProfile, type AthleteProfileResponse, type ProfileSport, type SyncJob, type TrainingPlanCreated, type TrainingZone } from "./api";

const workoutTemplates = {
  road_endurance: { name: "Fondo de ruta", sport: "road_cycling", steps: [
    { kind: "warmup", duration_type: "seconds", duration_value: 600 },
    { kind: "interval", duration_type: "seconds", duration_value: 2400 },
    { kind: "cooldown", duration_type: "seconds", duration_value: 300 },
  ] },
  mountain_endurance: { name: "Fondo MTB", sport: "mountain_biking", steps: [
    { kind: "warmup", duration_type: "seconds", duration_value: 600 },
    { kind: "interval", duration_type: "seconds", duration_value: 1800 },
    { kind: "cooldown", duration_type: "seconds", duration_value: 300 },
  ] },
  running_intervals: { name: "Intervalos de running", sport: "running", steps: [
    { kind: "warmup", duration_type: "seconds", duration_value: 600 },
    { kind: "repeat", repeat_count: 4, steps: [
      { kind: "interval", duration_type: "seconds", duration_value: 240 },
      { kind: "recovery", duration_type: "seconds", duration_value: 120 },
    ] },
    { kind: "cooldown", duration_type: "seconds", duration_value: 300 },
  ] },
  strength_basics: { name: "Fuerza · sentadillas", sport: "strength", steps: [
    { kind: "interval", duration_type: "repetitions", duration_value: 8, category: "SQUAT", exercise_name: "BARBELL_SQUAT" },
  ] },
  mobility_flow: { name: "Movilidad general", sport: "mobility", steps: [
    { kind: "warmup", duration_type: "seconds", duration_value: 300, notes: "Movilidad articular suave" },
    { kind: "interval", duration_type: "seconds", duration_value: 600, notes: "Secuencia de movilidad controlada" },
    { kind: "cooldown", duration_type: "seconds", duration_value: 300, notes: "Respiración y relajación" },
  ] },
} as const;

export async function startSync() {
  try {
    const job = await apiFetch<SyncJob>("/api/sync", { method: "POST" });
    redirect(`/?sync=${encodeURIComponent(job.id)}${job.recovery_job_id ? `&recovery=${encodeURIComponent(job.recovery_job_id)}` : ""}`);
  } catch (error) {
    // Next's redirect throws internally; let it complete.
    if (error && typeof error === "object" && "digest" in error) throw error;
    redirect("/?error=sync");
  }
}

export async function startHistorySync() {
  try {
    const job = await apiFetch<SyncJob>("/api/sync/history", { method: "POST" });
    redirect(`/?sync=${encodeURIComponent(job.id)}`);
  } catch (error) {
    if (error && typeof error === "object" && "digest" in error) throw error;
    redirect("/?error=history");
  }
}

export async function startOlderRecoverySync() {
  try {
    const result = await apiFetch<{ id: string | null; status: string }>("/api/recovery/sync/older", { method: "POST" });
    redirect(result.id ? `/?recovery=${encodeURIComponent(result.id)}` : "/?recovery_backfill=complete");
  } catch (error) {
    if (error && typeof error === "object" && "digest" in error) throw error;
    redirect("/?error=recovery-backfill");
  }
}

export async function startGarminMetricsSync(formData: FormData) {
  const start = String(formData.get("start_date") ?? "");
  const end = String(formData.get("end_date") ?? "");
  const query = new URLSearchParams({ start_date: start, end_date: end });
  try {
    const job = await apiFetch<{ id: string }>(`/api/garmin-metrics/sync?${query}`, { method: "POST" });
    redirect(`/?metric_job=${encodeURIComponent(job.id)}#garmin-metrics-title`);
  } catch (error) {
    if (error && typeof error === "object" && "digest" in error) throw error;
    redirect("/?error=garmin-metrics#garmin-metrics-title");
  }
}

export async function createReportSnapshot(formData: FormData) {
  const type = String(formData.get("period_type") ?? "week");
  const params = new URLSearchParams({ period_type: type });
  const ref = String(formData.get("reference_date") ?? "");
  const start = String(formData.get("start_date") ?? "");
  const end = String(formData.get("end_date") ?? "");
  if (type === "custom") { params.set("start_date", start); params.set("end_date", end); }
  else params.set("reference_date", ref);
  try {
    await apiFetch(`/api/reports/snapshots?${params}`, { method: "POST" });
    redirect(`/reports?saved=1&${params}`);
  } catch (error) {
    if (error && typeof error === "object" && "digest" in error) throw error;
    redirect(`/reports?error=snapshot&${params}`);
  }
}

function optionalNumber(value: FormDataEntryValue | null) {
  if (typeof value !== "string" || value.trim() === "") return null;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

export async function saveProfile(formData: FormData) {
  const sports = ["road_cycling", "mountain_biking", "running", "strength", "mobility"] as const;
  const zoneSports = formData.getAll("zone_sport").map(String);
  const zoneMetrics = formData.getAll("zone_metric").map(String);
  const zoneNames = formData.getAll("zone_name").map(String);
  const zoneMinimums = formData.getAll("zone_minimum").map(Number);
  const zoneMaximums = formData.getAll("zone_maximum").map(Number);
  const zoneEffectiveDates = formData.getAll("zone_effective_from").map(String);
  const zones: TrainingZone[] = zoneNames.map((name, index) => ({
    sport: zoneSports[index] as ProfileSport,
    metric: zoneMetrics[index] as TrainingZone["metric"],
    name,
    minimum: zoneMinimums[index],
    maximum: zoneMaximums[index],
    source: "user_declared",
    effective_from: zoneEffectiveDates[index] || null,
  }));
  const availability = Array.from({ length: 7 }, (_, weekday) => ({
    weekday,
    available_minutes: Number(formData.get(`day_${weekday}_minutes`) ?? 0),
    preferred_sports: sports.filter((sport) => formData.getAll(`day_${weekday}_sports`).includes(sport)),
  }));
  const text = (name: string) => {
    const value = String(formData.get(name) ?? "").trim();
    return value || null;
  };
  const payload: AthleteProfile = {
    display_name: text("display_name"),
    timezone: String(formData.get("timezone") ?? "America/Bogota"),
    unit_system: String(formData.get("unit_system") ?? "metric") as AthleteProfile["unit_system"],
    goal: text("goal"),
    ftp_watts: optionalNumber(formData.get("ftp_watts")),
    max_heart_rate_bpm: optionalNumber(formData.get("max_heart_rate_bpm")),
    sensors: formData.getAll("sensors").map(String) as AthleteProfile["sensors"],
    zones,
    availability,
  };
  try {
    await apiFetch<AthleteProfileResponse>("/api/profile", {
      method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
    });
    redirect("/profile?saved=1");
  } catch (error) {
    if (error && typeof error === "object" && "digest" in error) throw error;
    redirect("/profile?error=save");
  }
}

function planRedirect(planId?: string, start?: string, state?: string) {
  const query = new URLSearchParams();
  if (planId) query.set("plan", planId);
  if (start) query.set("start", start);
  if (state) query.set(state, "1");
  redirect(`/plan?${query.toString()}`);
}

export async function createPlan(formData: FormData) {
  const start = String(formData.get("start_date") ?? "");
  const weekStart = String(formData.get("week_start") ?? start);
  try {
    const result = await apiFetch<TrainingPlanCreated>("/api/plans", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: formData.get("name"), goal: formData.get("goal") || null, start_date: start, end_date: formData.get("end_date"), status: "draft" }),
    });
    planRedirect(result.plan.id, weekStart, "created");
  } catch (error) {
    if (error && typeof error === "object" && "digest" in error) throw error;
    planRedirect(undefined, weekStart, "error");
  }
}

export async function createPlannedSession(formData: FormData) {
  const planId = String(formData.get("plan_id"));
  const start = String(formData.get("week_start") ?? "");
  try {
    const status = String(formData.get("status") || "planned");
    await apiFetch(`/api/plans/${encodeURIComponent(planId)}/sessions`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        title: formData.get("title"), sport: status === "rest" ? null : formData.get("sport"), local_date: formData.get("local_date"),
        start_time: formData.get("start_time") || null, duration_minutes: optionalNumber(formData.get("duration_minutes")),
          status, notes: formData.get("notes") || null,
          workout_id: status === "rest" ? null : formData.get("workout_id") || null,
      }),
    });
    planRedirect(planId, start, "saved");
  } catch (error) {
    if (error && typeof error === "object" && "digest" in error) throw error;
    planRedirect(planId, start, "error");
  }
}

export async function updatePlannedSession(formData: FormData) {
  const planId = String(formData.get("plan_id"));
  const sessionId = String(formData.get("session_id"));
  const start = String(formData.get("week_start") ?? "");
  try {
    const status = String(formData.get("status"));
    await apiFetch(`/api/plans/${encodeURIComponent(planId)}/sessions/${encodeURIComponent(sessionId)}`, {
      method: "PATCH", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        title: formData.get("title"), sport: status === "rest" ? null : formData.get("sport"), local_date: formData.get("local_date"),
        start_time: formData.get("start_time") || null, duration_minutes: optionalNumber(formData.get("duration_minutes")),
        status, notes: formData.get("notes") || null,
        matched_activity_id: formData.get("matched_activity_id") || null,
          workout_id: status === "rest" ? null : formData.get("workout_id") || null,
      }),
    });
    planRedirect(planId, start, "saved");
  } catch (error) {
    if (error && typeof error === "object" && "digest" in error) throw error;
    planRedirect(planId, start, "error");
  }
}

export async function createPlanReview(formData: FormData) {
  const planId = String(formData.get("plan_id"));
  const weekStart = String(formData.get("week_start"));
  try {
    await apiFetch(`/api/plans/${encodeURIComponent(planId)}/reviews`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ week_start: weekStart }),
    });
    planRedirect(planId, weekStart, "review_created");
  } catch (error) {
    if (error && typeof error === "object" && "digest" in error) throw error;
    planRedirect(planId, weekStart, "review_error");
  }
}

export async function decidePlanReview(formData: FormData) {
  const planId = String(formData.get("plan_id"));
  const jobId = String(formData.get("job_id"));
  const weekStart = String(formData.get("week_start"));
  const decision = String(formData.get("decision"));
  if (!(decision === "accept" || decision === "reject" || decision === "cancel")) {
    planRedirect(planId, weekStart, "review_error");
  }
  try {
    await apiFetch(`/api/plans/${encodeURIComponent(planId)}/reviews/${encodeURIComponent(jobId)}/${decision}`, { method: "POST" });
    planRedirect(planId, weekStart, `review_${decision}`);
  } catch (error) {
    if (error && typeof error === "object" && "digest" in error) throw error;
    planRedirect(planId, weekStart, "review_error");
  }
}

export async function savePlanReviewSchedule(formData: FormData) {
  const planId = String(formData.get("plan_id"));
  const weekStart = String(formData.get("week_start"));
  try {
    await apiFetch(`/api/plans/${encodeURIComponent(planId)}/review-schedule`, {
      method: "PUT", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        enabled: formData.get("enabled") === "on",
        paused: formData.get("paused") === "on",
        weekday: Number(formData.get("weekday")),
        local_time: formData.get("local_time"), timezone: formData.get("timezone"),
      }),
    });
    planRedirect(planId, weekStart, "schedule_saved");
  } catch (error) {
    if (error && typeof error === "object" && "digest" in error) throw error;
    planRedirect(planId, weekStart, "review_error");
  }
}

export async function deletePlannedSession(formData: FormData) {
  const planId = String(formData.get("plan_id"));
  const sessionId = String(formData.get("session_id"));
  const start = String(formData.get("week_start") ?? "");
  try {
    await apiFetch(`/api/plans/${encodeURIComponent(planId)}/sessions/${encodeURIComponent(sessionId)}`, { method: "DELETE" });
    planRedirect(planId, start, "deleted");
  } catch (error) {
    if (error && typeof error === "object" && "digest" in error) throw error;
    planRedirect(planId, start, "error");
  }
}

export async function saveWorkout(formData: FormData) {
  const id = String(formData.get("workout_id") ?? "");
  try {
    const steps = JSON.parse(String(formData.get("steps_json") ?? "[]"));
    const payload = { name: String(formData.get("name") ?? "").trim(), sport: String(formData.get("sport") ?? "running"), steps };
    const path = id ? `/api/workouts/${encodeURIComponent(id)}` : "/api/workouts";
    const result = await apiFetch<{ workout: { id: string } }>(path, {
      method: id ? "PUT" : "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
    });
    redirect(`/workouts?workout=${encodeURIComponent(result.workout.id)}&saved=1`);
  } catch (error) {
    if (error && typeof error === "object" && "digest" in error) throw error;
    redirect(id ? `/workouts?workout=${encodeURIComponent(id)}&error=save` : "/workouts?error=save");
  }
}

export async function createWorkoutFromTemplate(formData: FormData) {
  const templateId = String(formData.get("template_id") ?? "") as keyof typeof workoutTemplates;
  const template = workoutTemplates[templateId];
  if (!template) redirect("/workouts?error=template");
  try {
    const result = await apiFetch<{ workout: { id: string } }>("/api/workouts", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: template.name, sport: template.sport, steps: template.steps }),
    });
    redirect(`/workouts?workout=${encodeURIComponent(result.workout.id)}&created=1`);
  } catch (error) {
    if (error && typeof error === "object" && "digest" in error) throw error;
    redirect("/workouts?error=template");
  }
}

export async function deleteWorkout(formData: FormData) {
  const id = String(formData.get("workout_id") ?? "");
  try {
    await apiFetch(`/api/workouts/${encodeURIComponent(id)}`, { method: "DELETE" });
    redirect("/workouts?deleted=1");
  } catch (error) {
    if (error && typeof error === "object" && "digest" in error) throw error;
    redirect(`/workouts?workout=${encodeURIComponent(id)}&error=delete`);
  }
}

export async function publishWorkout(formData: FormData) {
  const id = String(formData.get("workout_id") ?? "");
  const revision = Number(formData.get("revision"));
  const calendarDate = String(formData.get("calendar_date") ?? "") || null;
  const deviceId = String(formData.get("device_id") ?? "") || null;
  const suffix = `workout=${encodeURIComponent(id)}`;
  if (formData.get("confirm") !== "yes") redirect(`/workouts?${suffix}&error=confirm`);
  const idempotencyKey = createHash("sha256").update([id, revision, calendarDate ?? "", deviceId ?? ""].join("\0")).digest("hex");
  try {
    const result = await apiFetch<{ id: string }>(`/api/workouts/${encodeURIComponent(id)}/publish`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ confirm: true, revision, preview_hash: formData.get("preview_hash"),
        idempotency_key: idempotencyKey, calendar_date: calendarDate, device_id: deviceId }),
    });
    redirect(`/workouts?${suffix}&operation=${encodeURIComponent(result.id)}`);
  } catch (error) {
    if (error && typeof error === "object" && "digest" in error) throw error;
    redirect(`/workouts?${suffix}&error=publish`);
  }
}

export async function retryWorkoutPublication(formData: FormData) {
  const id = String(formData.get("workout_id") ?? "");
  const operationId = String(formData.get("operation_id") ?? "");
  try {
    const result = await apiFetch<{ id: string }>(`/api/publications/${encodeURIComponent(operationId)}/retry`, { method: "POST" });
    redirect(`/workouts?workout=${encodeURIComponent(id)}&operation=${encodeURIComponent(result.id)}`);
  } catch (error) {
    if (error && typeof error === "object" && "digest" in error) throw error;
    redirect(`/workouts?workout=${encodeURIComponent(id)}&operation=${encodeURIComponent(operationId)}&error=retry`);
  }
}

function exerciseFields(formData: FormData) {
  const optionalInteger = (name: string) => optionalNumber(formData.get(name));
  const optionalText = (name: string) => String(formData.get(name) ?? "").trim() || null;
  return {
    name: String(formData.get("exercise_name") ?? "").trim(),
    body_region: optionalText("body_region"),
    instructions: optionalText("instructions"),
    sets: optionalInteger("sets"),
    repetitions: optionalInteger("repetitions"),
    load_kg: optionalNumber(formData.get("load_kg")),
    duration_seconds: optionalInteger("duration_seconds"),
    rest_seconds: optionalInteger("rest_seconds"),
  };
}

export async function saveExercise(formData: FormData) {
  const planId = String(formData.get("plan_id"));
  const sessionId = String(formData.get("session_id"));
  const exerciseId = String(formData.get("exercise_id") ?? "");
  const start = String(formData.get("week_start") ?? "");
  try {
    await apiFetch(`/api/plans/${encodeURIComponent(planId)}/sessions/${encodeURIComponent(sessionId)}/exercises${exerciseId ? `/${encodeURIComponent(exerciseId)}` : ""}`, {
      method: exerciseId ? "PATCH" : "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(exerciseFields(formData)),
    });
    planRedirect(planId, start, "exercise_saved");
  } catch (error) {
    if (error && typeof error === "object" && "digest" in error) throw error;
    planRedirect(planId, start, "exercise_error");
  }
}

export async function deleteExercise(formData: FormData) {
  const planId = String(formData.get("plan_id"));
  const sessionId = String(formData.get("session_id"));
  const exerciseId = String(formData.get("exercise_id"));
  const start = String(formData.get("week_start") ?? "");
  try {
    await apiFetch(`/api/plans/${encodeURIComponent(planId)}/sessions/${encodeURIComponent(sessionId)}/exercises/${encodeURIComponent(exerciseId)}`, { method: "DELETE" });
    planRedirect(planId, start, "exercise_deleted");
  } catch (error) {
    if (error && typeof error === "object" && "digest" in error) throw error;
    planRedirect(planId, start, "exercise_error");
  }
}

export async function saveExerciseExecution(formData: FormData) {
  const id = String(formData.get("execution_id") ?? "").trim();
  try {
    const exercises = JSON.parse(String(formData.get("exercises_json") ?? "[]"));
    const payload = {
      local_date: String(formData.get("local_date") ?? ""),
      sport: String(formData.get("sport") ?? "strength"),
      title: String(formData.get("title") ?? "").trim(),
      notes: String(formData.get("notes") ?? "").trim() || null,
      planned_session_id: String(formData.get("planned_session_id") ?? "").trim() || null,
      activity_external_id: String(formData.get("activity_external_id") ?? "").trim() || null,
      exercises,
    };
    await apiFetch(`/api/executions${id ? `/${encodeURIComponent(id)}` : ""}`, {
      method: id ? "PUT" : "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    redirect("/executions?saved=1");
  } catch (error) {
    if (error && typeof error === "object" && "digest" in error) throw error;
    redirect(`/executions?error=save${id ? `&edit=${encodeURIComponent(id)}` : ""}`);
  }
}

export async function deleteExerciseExecution(formData: FormData) {
  const id = String(formData.get("execution_id") ?? "");
  try {
    await apiFetch(`/api/executions/${encodeURIComponent(id)}`, { method: "DELETE" });
    redirect("/executions?deleted=1");
  } catch (error) {
    if (error && typeof error === "object" && "digest" in error) throw error;
    redirect(`/executions?error=delete`);
  }
}
