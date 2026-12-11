"use server";

import { redirect } from "next/navigation";
import { apiFetch, type ActivityDetail, type ActivityPower, type ActivitySeries } from "../../api";

export async function loadActivityDetail(formData: FormData) {
  const id = formData.get("activity_id");
  if (typeof id !== "string" || !/^[A-Za-z0-9_-]{1,80}$/.test(id)) redirect("/");

  let failed = false;
  try {
    await apiFetch<ActivityDetail>(`/api/activities/${encodeURIComponent(id)}/detail-sync`, { method: "POST" });
  } catch {
    failed = true;
  }

  redirect(`/activities/${encodeURIComponent(id)}${failed ? "?detail_error=1" : ""}`);
}

export async function loadActivitySplits(formData: FormData) {
  const id = formData.get("activity_id");
  if (typeof id !== "string" || !/^[A-Za-z0-9_-]{1,80}$/.test(id)) redirect("/");

  let failed = false;
  try {
    await apiFetch<ActivityDetail>(`/api/activities/${encodeURIComponent(id)}/splits-sync`, { method: "POST" });
  } catch {
    failed = true;
  }

  redirect(`/activities/${encodeURIComponent(id)}?${failed ? "splits_error=1" : "splits=loaded"}#activity-splits-title`);
}

export async function loadActivityPower(formData: FormData) {
  const id = formData.get("activity_id");
  if (typeof id !== "string" || !/^[A-Za-z0-9_-]{1,80}$/.test(id)) redirect("/");
  let failed = false;
  try {
    await apiFetch<ActivityPower>(`/api/activities/${encodeURIComponent(id)}/power-sync`, { method: "POST" }, 180000);
  } catch {
    failed = true;
  }
  redirect(`/activities/${encodeURIComponent(id)}?${failed ? "power_error=1" : "power=loaded"}#activity-power-title`);
}

export async function loadActivitySeries(formData: FormData) {
  const id = formData.get("activity_id");
  if (typeof id !== "string" || !/^[A-Za-z0-9_-]{1,80}$/.test(id)) redirect("/");
  let failed = false;
  try {
    await apiFetch<ActivitySeries>(`/api/activities/${encodeURIComponent(id)}/series-sync?refresh=true`, { method: "POST" }, 180000);
  } catch {
    failed = true;
  }
  redirect(`/activities/${encodeURIComponent(id)}?${failed ? "series_error=1" : "series=loaded"}#activity-series-title`);
}
