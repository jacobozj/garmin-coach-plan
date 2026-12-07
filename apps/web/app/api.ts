export type Activity = {
  id: string;
  name: string;
  type: string | null;
  local_date: string | null;
  duration_seconds: number | null;
  distance_meters: number | null;
};

export type ActivityPage = {
  mode: "demo" | "real";
  source: "synthetic" | "garmin";
  total: number;
  offset: number;
  limit: number;
  activities: Activity[];
};

export type AnalyticsMetric = {
  value: number | null;
  unit: string;
  sample_count: number;
  eligible_count: number;
  coverage_percent: number;
  source: string;
  available?: boolean;
  reason?: string;
  basis?: string;
  interpretation?: string;
};

export type AnalyticsSummary = {
  mode: "demo" | "real";
  source: "synthetic" | "garmin";
  timezone: string;
  start_date: string;
  end_date: string;
  activity_count: number;
  disciplines: Record<string, {
    activity_count: number;
    duration_seconds: AnalyticsMetric;
    distance_meters: AnalyticsMetric;
    recorded_duration_pace_seconds_per_km?: AnalyticsMetric;
    executed_set_volume?: AnalyticsMetric;
    execution_session_count?: AnalyticsMetric;
    executed_set_count?: AnalyticsMetric;
    execution_exercise_count?: AnalyticsMetric;
    execution_duration_seconds?: AnalyticsMetric;
    plan_adherence?: {
      completed_sessions: number;
      eligible_sessions: number;
      percent: number | null;
      unit: "percent";
      source: string;
    };
  }>;
};

export type GarminMetricField = { value: number | string | Record<string, unknown>; unit: string; source: string; carried_forward?: boolean };
export type GarminMetricSnapshotPayload = {
  daily: Record<string, GarminMetricField>;
  readiness: Record<string, GarminMetricField>;
  training: Record<string, GarminMetricField>;
  load_balance: Record<string, GarminMetricField>;
  hrv: Record<string, GarminMetricField>;
  source: "synthetic_fixture" | "garmin";
};
export type GarminMetricDay = { date: string; metrics: GarminMetricSnapshotPayload | null; updated_at: string | null };
export type TrainingEstimateComponent = {
  label: string; score: number | null; current: number; baseline: number | null;
  samples: number; reason: string | null;
};
export type TrainingEstimates = {
  recovery: {
    score: number | null; unit: string; status: "estimated" | "insufficient_data";
    as_of: string; available_signals: number; total_signals: number;
    components: Record<string, TrainingEstimateComponent>; baseline_days: number;
    method: string; source: "local_estimate";
  };
  load: {
    status: "estimated" | "insufficient_data" | "needs_max_heart_rate"; as_of: string;
    window_days?: number; weighted_points?: number | null; zone_minutes?: Record<string, number>;
    zones?: { zone: number; range_percent_max_hr: string; weight: number; minutes: number }[];
    eligible_activities?: number; activities_with_estimate?: number;
    activities_using_hr_series?: number; activities_using_average_hr?: number;
    method?: string; source: "local_estimate"; reason?: string | null;
  };
};
export type GarminMetricsPage = {
  mode: "synthetic" | "garmin";
  start_date: string;
  end_date: string;
  timezone: string;
  days_with_data: number;
  eligible_days: number;
  coverage: Record<string, Record<string, { sample_count: number; eligible_days: number; coverage_percent: number }>>;
  days: GarminMetricDay[];
  latest_sync: GarminMetricsSyncJob | null;
  estimates: TrainingEstimates;
};
export type GarminMetricsSyncJob = {
  id: string; status: "queued" | "running" | "succeeded" | "partial" | "needs_auth";
  start_date: string; end_date: string; next_date: string; processed_days: number;
  last_error: string | null; updated_at: string;
};

export type ActivityDetail = {
  mode: "demo" | "real";
  activity: Activity & {
    detail_status: "unloaded" | "loaded" | "empty";
    detail_loaded_at: string | null;
    detail: Record<string, unknown> | null;
    splits_status: "unloaded" | "loaded" | "empty";
    splits_loaded_at: string | null;
    splits: { activity_id: string | number; lap_count: number; laps: Record<string, unknown>[] } | null;
    power_status: "unsupported" | "unloaded" | "loaded" | "empty";
    power_loaded_at: string | null;
    power_summary: ActivityPowerSummary | null;
    series_status: "unloaded" | "loaded" | "empty";
    series_loaded_at: string | null;
    series_summary: ActivitySeriesSummary | null;
    metrics: {
      moving_duration_seconds: number | null;
      avg_hr_bpm: number | null;
      max_hr_bpm: number | null;
      calories: number | null;
    };
  };
};

export type ActivitySeriesSample = { timestamp: string; value: number };
export type ActivitySeriesMetric = {
  unit: string;
  sample_count: number;
  coverage_percent: number;
  first_timestamp: string | null;
  last_timestamp: string | null;
  ambiguous_record_count: number;
  duplicate_timestamp_count: number;
  samples: ActivitySeriesSample[];
};
export type ActivitySeriesSummary = {
  source: "garmin_original_fit" | null;
  record_count: number | null;
  metrics: Record<string, Omit<ActivitySeriesMetric, "samples">>;
};
export type ActivitySeries = {
  mode: "demo" | "real";
  activity_id: string;
  status: "unloaded" | "loaded" | "empty";
  loaded_at: string | null;
  source: "garmin_original_fit" | null;
  record_count: number | null;
  metrics: Record<string, ActivitySeriesMetric> | null;
};

export type ActivityPowerSummary = {
  source: "FIT original";
  unit: "W";
  record_count: number;
  sample_count: number;
  coverage_percent: number;
  first_timestamp: string | null;
  last_timestamp: string | null;
  median_interval_seconds: number | null;
  sample_frequency_hz: number | null;
  gap_count: number;
  ambiguous_record_count: number;
  duplicate_timestamp_count: number;
  avg_watts: number | null;
  max_watts: number | null;
  normalized_watts: number | null;
};

export type ActivityPower = {
  mode: "demo" | "real";
  activity_id: string;
  status: "unsupported" | "unloaded" | "loaded" | "empty";
  loaded_at: string | null;
  summary: ActivityPowerSummary | null;
  power_curve?: {
    status: "loaded" | "empty" | "invalid_cache";
    source: "synthetic_fixture" | "garmin_fit_original";
    selected_field_source: "fit_standard" | "connect_iq" | null;
    excluded_source_sample_count: number;
    unit: "W";
    record_count: number;
    sample_count: number;
    coverage_percent: number;
    invalid_sample_count: number;
    duplicate_timestamp_count: number;
    gap_count: number;
    median_interval_seconds: number | null;
    method: string;
    points: { duration_seconds: number; max_average_watts: number | null; qualifying_windows: number }[];
  } | null;
  developer_field_candidates: {
    application_id: string | null;
    developer_data_index: number;
    field_definition_number: number;
    name: string | null;
    units: string | null;
    fit_base_type_id: number | null;
  }[];
  samples: {
    timestamp: string; watts: number; unit: "watts" | "W"; field_name: string;
    definition_number: number; source: "fit_standard" | "connect_iq";
    application_id: string | null; developer_data_index: number | null;
  }[];
};

export type SyncJob = {
  id: string;
  full_history: boolean;
  recovery_job_id?: string;
  status: string;
  page_count: number;
  processed_count: number;
  oldest_date_reached: string | null;
  last_error: string | null;
};

export type RecoveryJob = {
  id: string;
  status: string;
  processed_days: number;
  start_date: string;
  end_date: string;
  last_error: string | null;
};

export type RecoveryDay = {
  date: string;
  metrics: Record<string, { value: number; unit: string; source: "synthetic" | "garmin" }>;
};

export type RecoveryPage = {
  mode: "demo" | "real";
  start_date: string;
  end_date: string;
  days_with_data: number;
  days: RecoveryDay[];
};

export type ConnectionStatus = {
  mode: "demo" | "real";
  mcp_state?: "starting" | "ready" | "unavailable" | "stopped" | "not_applicable";
  mcp_ready: boolean;
  mcp_connecting: boolean;
  mcp_last_operation?: string | null;
  mcp_last_duration_ms?: number | null;
  mcp_last_success_at?: string | null;
  mcp_last_failure_at?: string | null;
  mcp_last_error_code?: "startup_failed" | "request_failed" | "tool_error" | null;
  garmin_auth_status?: "unverified" | "not_applicable";
  garmin_tokens_present: boolean;
};

export type CacheStatus = {
  mode: "demo" | "real";
  timezone: string;
  activities_last_success: string | null;
  recovery_last_success: string | null;
};

export type ProfileSport = "road_cycling" | "mountain_biking" | "running" | "strength" | "mobility";
export type TrainingZone = {
  sport: ProfileSport;
  metric: "heart_rate_bpm" | "power_watts" | "pace_seconds_per_km";
  name: string;
  minimum: number;
  maximum: number;
  source: "user_declared";
  effective_from: string | null;
};
export type AthleteProfile = {
  display_name: string | null;
  timezone: string;
  unit_system: "metric" | "imperial";
  goal: string | null;
  ftp_watts: number | null;
  max_heart_rate_bpm: number | null;
  sensors: ("heart_rate" | "power_meter" | "cadence" | "running_dynamics" | "sleep_tracking")[];
  zones: TrainingZone[];
  availability: { weekday: number; available_minutes: number; preferred_sports: ProfileSport[] }[];
};
export type AthleteProfileResponse = {
  profile: AthleteProfile | null;
  source: "user_declared" | null;
  updated_at: string | null;
};

export type PlannedSport = ProfileSport;
export type PlannedSession = {
  id: string;
  plan_id: string;
  title: string;
  sport: PlannedSport | null;
  local_date: string;
  start_time: string | null;
  duration_minutes: number | null;
  status: "draft" | "planned" | "rest" | "postponed" | "completed";
  notes: string | null;
  source: "manual" | "plan_engine";
  revision: number;
  matched_activity_id: string | null;
  workout_id: string | null;
};
export type LocalWorkout = { id: string; name: string; sport: PlannedSport; revision: number; steps: unknown[]; updated_at: string };
export type TrainingPlan = {
  id: string;
  name: string;
  goal: string | null;
  start_date: string;
  end_date: string;
  status: "draft" | "planned";
  revision: number;
  source: "manual";
  sessions?: PlannedSession[];
};
export type TrainingPlanPage = { timezone: string; plans: TrainingPlan[] };
export type TrainingPlanResponse = { timezone: string; plan: TrainingPlan; sessions: PlannedSession[] };
export type TrainingPlanCreated = { timezone: string; plan: TrainingPlan };

export type PlanReviewSchedule = {
  plan_id: string;
  enabled: boolean;
  paused: boolean;
  weekday: number;
  local_time: string;
  timezone: string;
  updated_at: string | null;
};
export type PlanReviewChange = {
  action: "add" | "update" | "unchanged";
  date: string;
  session_id: string | null;
  reason_code: string;
  reason: string;
  current: { sport: string | null; duration_minutes: number | null; workout_id: string | null } | null;
  proposed: { local_date: string; sport: string; duration_minutes: number; workout_id: string | null } | null;
  workout_change?: { before: string | null; after: string | null; reason: string };
  evidence?: { recent_samples?: number; observed_median_minutes?: number; recent_weekly_minutes?: number };
};
export type PlanReviewJob = {
  id: string;
  plan_id: string;
  week_start: string;
  state: "queued" | "running" | "pending_approval" | "accepted" | "rejected" | "cancelled" | "failed" | "stale" | "needs_input" | "no_changes";
  baseline_revision: number;
  proposal: {
    changes: PlanReviewChange[];
    summary: { adds: number; updates: number; unchanged: number };
    approval_required: boolean;
    external_effect: boolean;
    plan_engine?: { reasons: { code: string; message: string }[] };
  } | null;
  created_at: string;
  updated_at: string;
  decided_at: string | null;
  last_error_code: string | null;
};

export type ExecutionSet = { repetitions: number | null; load_kg: number | null; notes: string | null };
export type ExecutionExercise = {
  ordinal: number;
  name: string;
  body_region: string | null;
  duration_seconds: number | null;
  notes: string | null;
  sets: ExecutionSet[];
};
export type ExerciseExecution = {
  id: string;
  local_date: string;
  sport: "strength" | "mobility";
  title: string;
  notes: string | null;
  planned_session_id: string | null;
  activity_external_id: string | null;
  source: "manual";
  exercises: ExecutionExercise[];
  created_at: string;
  updated_at: string;
};
export type PlannedExercise = {
  id: string;
  session_id: string;
  ordinal: number;
  name: string;
  body_region: string | null;
  instructions: string | null;
  sets: number | null;
  repetitions: number | null;
  load_kg: number | null;
  duration_seconds: number | null;
  rest_seconds: number | null;
  source: "manual";
};
export type PlannedExerciseList = { timezone: string; session_id: string; exercises: PlannedExercise[] };

const base = process.env.API_BASE_URL ?? "http://127.0.0.1:8000";

export async function apiFetch<T>(path: string, options: RequestInit = {}, timeoutMs = 10000): Promise<T> {
  const token = process.env.INTERNAL_API_TOKEN;
  const response = await fetch(`${base}${path}`, {
    ...options,
    cache: "no-store",
    headers: {
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...options.headers,
    },
    signal: options.signal ?? AbortSignal.timeout(timeoutMs),
  });
  if (!response.ok) throw new Error(`API respondió ${response.status}`);
  return (await response.json()) as T;
}
