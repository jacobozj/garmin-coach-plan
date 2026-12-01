"use server";

import { redirect } from "next/navigation";
import { apiFetch, type SyncJob } from "./api";

export async function startSync() {
  try {
    const job = await apiFetch<SyncJob>("/api/sync", { method: "POST" });
    redirect(`/?sync=${encodeURIComponent(job.id)}`);
  } catch (error) {
    // Next's redirect throws internally; let it complete.
    if (error && typeof error === "object" && "digest" in error) throw error;
    redirect("/?error=sync");
  }
}
