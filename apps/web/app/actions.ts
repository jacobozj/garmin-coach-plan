"use server";

import { redirect } from "next/navigation";
import { apiFetch, type AthleteProfile, type AthleteProfileResponse, type ProfileSport, type SyncJob, type TrainingZone } from "./api";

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
