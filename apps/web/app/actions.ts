"use server";

import { redirect } from "next/navigation";
import { apiFetch, type SyncJob } from "./api";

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
