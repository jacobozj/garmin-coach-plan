"""Garmin Coach API: cached activities and durable sync jobs."""

import asyncio
import hmac
import os
from contextlib import asynccontextmanager
from dataclasses import asdict

from datetime import date, datetime, timedelta, timezone

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from .activity_analytics import ActivityComparisonRequest, compare_activities, power_duration_curve
from .athlete_profile import AthleteProfileInput
from .garmin.demo import DemoGarminGateway, SYNTHETIC_CONNECT_IQ_APP_ID
from .garmin.activity_detail import curate_activity_detail
from .garmin.activity_splits import curate_activity_splits
from .garmin.activity_power import PAGE_LIMIT, PowerCollector, PowerField, chart_samples, configured_fields, empty_power_result, mapping_hash
from .garmin.activity_series import ActivitySeriesCollector, PAGE_LIMIT as SERIES_PAGE_LIMIT, chart_samples as chart_series_samples
from .garmin.gateway import GarminGateway, GarminUnavailable, WorkoutPublicationGateway
from .garmin.mcp_client import LocalMcpGarminGateway, LocalMcpWorkoutPublicationGateway
from .overview import activity_overview
from .planning_api import create_planning_router
from .plan_review_api import create_plan_review_router
from .plan_reviews import PlanReviewService
from .exercise_executions import create_exercise_execution_router
from .publication_api import create_publication_router
from .operations_diagnostics import create_operations_diagnostics_router
from .reporting import create_reports_router
from .training_metrics import training_metrics
from .workout_api import create_workout_router
from .garmin_metrics_api import create_garmin_metrics_router
from .garmin_metrics_sync import GarminMetricsSyncService
from .persistence.database import make_session_factory
from .persistence.models import Activity, AthleteProfile, DailyMetric, ExerciseExecutionLog, RecoverySyncJob, SyncJob
from .recovery_sync import MAX_RANGE_DAYS, RecoverySyncService, recovery_job_dict
from .sync import SyncService, job_dict


def utc_isoformat(value: datetime | None) -> str | None:
    if value is None:
        return None
    aware = value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
    return aware.isoformat()


def activity_dict(row: Activity) -> dict:
    return {
        "id": row.external_id, "name": row.name, "type": row.sport,
        "start_utc": utc_isoformat(row.start_utc),
        "local_date": row.local_date.isoformat() if row.local_date else None,
        "duration_seconds": row.duration_s, "distance_meters": row.distance_m,
    }


def create_app(
    gateway: GarminGateway | None = None,
    sessions: sessionmaker[Session] | None = None,
    publication_gateway: WorkoutPublicationGateway | None = None,
) -> FastAPI:
    mode = os.getenv("GARMIN_MODE", "demo").lower()
    if mode not in {"demo", "real"}:
        raise ValueError("GARMIN_MODE must be demo or real")
    environment = os.getenv("APP_ENV", "local").lower()
    if environment not in {"local", "cloud"}:
        raise ValueError("APP_ENV must be local or cloud")
    internal_token = os.getenv("INTERNAL_API_TOKEN", "")
    if environment == "cloud" and len(internal_token) < 32:
        raise ValueError("INTERNAL_API_TOKEN must contain at least 32 characters in cloud mode")
    workout_writes_enabled = os.getenv("GARMIN_WORKOUT_WRITES_ENABLED", "false").lower() in {"1", "true", "yes"}
    if workout_writes_enabled and (mode != "real" or environment != "local"):
        raise ValueError("GARMIN_WORKOUT_WRITES_ENABLED requiere GARMIN_MODE=real y APP_ENV=local")
    if gateway is None:
        gateway = (
            DemoGarminGateway() if mode == "demo" else LocalMcpGarminGateway()
        )
    if publication_gateway is None:
        publication_gateway = LocalMcpWorkoutPublicationGateway() if workout_writes_enabled else DemoGarminGateway()
    sessions = sessions or make_session_factory()
    account_id = "demo" if mode == "demo" else "primary"
    sync = SyncService(sessions, gateway, os.getenv("APP_TIMEZONE", "America/Bogota"), account_id)
    recovery_sync = RecoverySyncService(sessions, gateway, account_id)
    garmin_metrics_sync = GarminMetricsSyncService(
        sessions, gateway, account_id, "synthetic" if mode == "demo" else "garmin",
    )
    activity_source = "synthetic_fixture" if mode == "demo" else "garmin_activity_summary"
    plan_review_service = PlanReviewService(sessions, account_id, activity_source)
    tasks: set[asyncio.Task] = set()
    mcp_start_task: asyncio.Task | None = None
    publication_mcp_start_task: asyncio.Task | None = None
    detail_sync_lock = asyncio.Lock()
    splits_sync_lock = asyncio.Lock()
    power_sync_lock = asyncio.Lock()
    series_sync_lock = asyncio.Lock()
    plan_review_scheduler_task: asyncio.Task | None = None
    power_fields = configured_fields(os.getenv("GARMIN_CONNECT_IQ_POWER_FIELDS"))
    if mode == "demo":
        power_fields += (PowerField("synthetic_ci_power", 42, "watts", "connect_iq",
                                    SYNTHETIC_CONNECT_IQ_APP_ID, 7),)
    current_power_mapping = mapping_hash(power_fields)

    def cycling(row: Activity) -> bool:
        return row.sport in {"road_biking", "mountain_biking", "cycling"}

    def power_status(row: Activity) -> str:
        if not cycling(row):
            return "unsupported"
        if row.power_loaded_at is None:
            return "unloaded"
        if not row.power_json or row.power_json.get("mapping_hash") != current_power_mapping:
            return "unloaded"
        return "loaded" if row.power_json and row.power_json.get("sample_count") else "empty"

    def power_response(activity_id: str) -> dict:
        with sessions() as db:
            row = db.scalar(select(Activity).where(
                Activity.account_id == account_id, Activity.external_id == activity_id,
            ))
            if row is None:
                raise HTTPException(status_code=404, detail="Actividad no encontrada")
            cached = row.power_json or {}
            status = power_status(row)
            return {
                "mode": mode, "activity_id": activity_id,
                "status": status, "loaded_at": utc_isoformat(row.power_loaded_at) if status != "unloaded" else None,
                "summary": {key: value for key, value in cached.items() if key not in {"samples", "mapping_hash", "developer_field_candidates"}} if status in {"loaded", "empty"} else None,
                "developer_field_candidates": cached.get("developer_field_candidates", []) if status in {"loaded", "empty"} else [],
                "samples": chart_samples(cached.get("samples", [])) if status == "loaded" else [],
                "power_curve": power_duration_curve(
                    cached, "synthetic_fixture" if mode == "demo" else "garmin_fit_original",
                ) if status in {"loaded", "empty"} else None,
            }

    def activity_series_response(activity_id: str) -> dict:
        with sessions() as db:
            row = db.scalar(select(Activity).where(
                Activity.account_id == account_id, Activity.external_id == activity_id,
            ))
            if row is None:
                raise HTTPException(status_code=404, detail="Actividad no encontrada")
            cached = row.series_json or {}
            status = "unloaded" if row.series_loaded_at is None else cached.get("status", "empty")
            metrics = None
            if status in {"loaded", "empty"}:
                metrics = {}
                for key, metric in (cached.get("metrics") or {}).items():
                    metrics[key] = {
                        name: value for name, value in metric.items() if name != "samples"
                    }
                    metrics[key]["samples"] = chart_series_samples(metric.get("samples", [])) if status == "loaded" else []
            return {
                "mode": mode,
                "activity_id": activity_id,
                "status": status,
                "loaded_at": utc_isoformat(row.series_loaded_at) if row.series_loaded_at else None,
                "source": cached.get("source") if status in {"loaded", "empty"} else None,
                "record_count": cached.get("record_count") if status in {"loaded", "empty"} else None,
                "metrics": metrics,
            }

    async def run_activity_job(job_id: str) -> None:
        if mcp_start_task is not None:
            await mcp_start_task
        await sync.run_job(job_id)

    async def run_recovery_job(job_id: str) -> None:
        if mcp_start_task is not None:
            await mcp_start_task
        await recovery_sync.run_job(job_id)

    async def run_garmin_metrics_job(job_id: str) -> None:
        if mcp_start_task is not None:
            await mcp_start_task
        await garmin_metrics_sync.run_job(job_id)

    def launch(job_id: str) -> None:
        if any(not task.done() and task.get_name() == job_id for task in tasks):
            return
        task = asyncio.create_task(run_activity_job(job_id), name=job_id)
        tasks.add(task)
        task.add_done_callback(tasks.discard)

    def launch_recovery(job_id: str) -> None:
        if any(not task.done() and task.get_name() == job_id for task in tasks):
            return
        task = asyncio.create_task(run_recovery_job(job_id), name=job_id)
        tasks.add(task)
        task.add_done_callback(tasks.discard)

    def launch_garmin_metrics(job_id: str) -> None:
        if any(not task.done() and task.get_name() == job_id for task in tasks):
            return
        task = asyncio.create_task(run_garmin_metrics_job(job_id), name=job_id)
        tasks.add(task)
        task.add_done_callback(tasks.discard)

    def launch_plan_review(job_id: str) -> None:
        task_name = f"plan-review-{job_id}"
        if any(not task.done() and task.get_name() == task_name for task in tasks):
            return
        task = asyncio.create_task(asyncio.to_thread(plan_review_service.run_job, job_id), name=task_name)
        tasks.add(task)
        task.add_done_callback(tasks.discard)

    async def dispatch_scheduled_plan_reviews() -> None:
        while True:
            for job_id in plan_review_service.queue_due_scheduled():
                launch_plan_review(job_id)
            for job_id in plan_review_service.queued_ids():
                launch_plan_review(job_id)
            await asyncio.sleep(30)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        nonlocal mcp_start_task, publication_mcp_start_task, plan_review_scheduler_task
        if isinstance(gateway, LocalMcpGarminGateway):
            async def connect_garmin() -> None:
                try:
                    await gateway.start()
                except GarminUnavailable:
                    pass  # Cached data remains readable; /api/connection explains the state.

            mcp_start_task = asyncio.create_task(connect_garmin(), name="garmin-mcp-startup")
        if isinstance(publication_gateway, LocalMcpWorkoutPublicationGateway):
            async def connect_publication_gateway() -> None:
                try:
                    await publication_gateway.start()
                except GarminUnavailable:
                    pass  # Publishing routes report an unavailable gateway without claiming success.

            publication_mcp_start_task = asyncio.create_task(
                connect_publication_gateway(), name="garmin-workout-mcp-startup"
            )
        for job_id in sync.recover_interrupted():
            launch(job_id)
        for job_id in recovery_sync.recover_interrupted():
            launch_recovery(job_id)
        for job_id in garmin_metrics_sync.recover_interrupted():
            launch_garmin_metrics(job_id)
        for job_id in plan_review_service.recover_interrupted():
            launch_plan_review(job_id)
        plan_review_scheduler_task = asyncio.create_task(
            dispatch_scheduled_plan_reviews(), name="plan-review-scheduler",
        )
        yield
        if plan_review_scheduler_task is not None:
            plan_review_scheduler_task.cancel()
        for task in tasks:
            task.cancel()
        if mcp_start_task is not None:
            mcp_start_task.cancel()
        if publication_mcp_start_task is not None:
            publication_mcp_start_task.cancel()
        startup_tasks = [task for task in (mcp_start_task, publication_mcp_start_task,
                                           plan_review_scheduler_task) if task]
        if tasks or startup_tasks:
            await asyncio.gather(*tasks, *startup_tasks, return_exceptions=True)
        if isinstance(gateway, LocalMcpGarminGateway):
            await gateway.close()
        if isinstance(publication_gateway, LocalMcpWorkoutPublicationGateway):
            await publication_gateway.close()

    app = FastAPI(title="Garmin Coach API", version="0.2.0", lifespan=lifespan)
    app.include_router(create_planning_router(
        sessions, account_id, sync.zone,
        activity_source,
    ))
    app.include_router(create_plan_review_router(sessions, account_id, sync.zone.key, plan_review_service))
    app.include_router(create_exercise_execution_router(sessions, account_id))
    app.include_router(create_workout_router(sessions, account_id))
    # Publication remains synthetic unless its separate opt-in configuration is valid.
    app.state.synthetic_publication_gateway = publication_gateway
    app.include_router(create_publication_router(sessions, account_id, publication_gateway, True))
    app.include_router(create_operations_diagnostics_router(sessions, account_id, environment))
    app.include_router(create_reports_router(sessions, account_id, sync.zone,
                                             "synthetic" if mode == "demo" else "garmin"))
    app.include_router(create_garmin_metrics_router(
        sessions, account_id, sync.zone, garmin_metrics_sync, launch_garmin_metrics,
    ))

    @app.middleware("http")
    async def require_internal_token(request: Request, call_next):
        if environment == "cloud" and request.url.path != "/healthz":
            supplied = request.headers.get("authorization", "")
            if not hmac.compare_digest(supplied, f"Bearer {internal_token}"):
                return JSONResponse(status_code=401, content={"detail": "No autorizado"})
        return await call_next(request)

    @app.get("/healthz")
    async def healthz() -> dict:
        return {"status": "ok", "mode": mode}

    @app.get("/api/capabilities")
    async def capabilities() -> dict:
        try:
            tools = await gateway.capabilities()
        except GarminUnavailable as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        return {"mode": mode, "tools": [asdict(tool) for tool in tools]}

    @app.get("/api/connection")
    async def connection() -> dict:
        if isinstance(gateway, LocalMcpGarminGateway):
            return {
                "mode": mode,
                **gateway.connection_status(),
                "mcp_connecting": mcp_start_task is not None and not mcp_start_task.done(),
            }
        return {
            "mode": "demo", "mcp_state": "not_applicable", "mcp_ready": False, "mcp_connecting": False,
            "mcp_last_operation": None, "mcp_last_duration_ms": None,
            "mcp_last_success_at": None, "mcp_last_failure_at": None, "mcp_last_error_code": None,
            "garmin_auth_status": "not_applicable", "garmin_tokens_present": False,
        }

    @app.get("/api/cache-status")
    def cache_status() -> dict:
        with sessions() as db:
            activities_last_success = db.scalar(select(func.max(SyncJob.updated_at)).where(
                SyncJob.account_id == account_id, SyncJob.status == "succeeded",
            ))
            recovery_last_success = db.scalar(select(func.max(RecoverySyncJob.updated_at)).where(
                RecoverySyncJob.account_id == account_id, RecoverySyncJob.status == "succeeded",
            ))
        return {
            "mode": mode, "timezone": sync.zone.key,
            "activities_last_success": utc_isoformat(activities_last_success),
            "recovery_last_success": utc_isoformat(recovery_last_success),
        }

    @app.get("/api/overview")
    def overview(days: int = Query(default=28, ge=1, le=366), on_date: date | None = None) -> dict:
        with sessions() as db:
            demo_latest = db.scalar(select(func.max(Activity.local_date)).where(Activity.account_id == account_id)) if mode == "demo" else None
            end_date = on_date or demo_latest or datetime.now(sync.zone).date()
            summary = activity_overview(db, account_id, end_date, days)
        return {"mode": mode, "source": "synthetic" if mode == "demo" else "garmin", **summary}

    @app.get("/api/analytics/summary")
    def analytics_summary(from_date: date | None = None, to_date: date | None = None) -> dict:
        if (from_date is None) != (to_date is None):
            raise HTTPException(status_code=422, detail="Indica ambas fechas o ninguna")
        if from_date and to_date and from_date > to_date:
            raise HTTPException(status_code=422, detail="La fecha inicial supera la fecha final")
        with sessions() as db:
            demo_latest = db.scalar(select(func.max(Activity.local_date)).where(
                Activity.account_id == account_id,
            )) if mode == "demo" else None
            execution_latest = db.scalar(select(func.max(ExerciseExecutionLog.local_date)).where(
                ExerciseExecutionLog.account_id == account_id,
            )) if mode == "demo" else None
            end_date = to_date or max(filter(None, (demo_latest, execution_latest)), default=None) or datetime.now(sync.zone).date()
            start_date = from_date or end_date - timedelta(days=27)
            summary = training_metrics(
                db, account_id, start_date, end_date,
                activity_source="synthetic" if mode == "demo" else "garmin",
            )
        return {
            "mode": mode,
            "source": "synthetic" if mode == "demo" else "garmin",
            "timezone": sync.zone.key,
            **summary,
        }

    @app.post("/api/analytics/compare")
    def compare_activity_request(payload: ActivityComparisonRequest) -> dict:
        with sessions() as db:
            rows = db.scalars(select(Activity).where(
                Activity.account_id == account_id,
                Activity.external_id.in_(payload.activity_ids),
            )).all()
            by_id = {row.external_id: row for row in rows}
            missing = [activity_id for activity_id in payload.activity_ids if activity_id not in by_id]
            if missing:
                raise HTTPException(status_code=404, detail="Una o más actividades no están disponibles en la caché local")
            ordered_rows = [by_id[activity_id] for activity_id in payload.activity_ids]
            try:
                comparison = compare_activities(
                    ordered_rows,
                    "synthetic_fixture" if mode == "demo" else "garmin_activity_cache",
                )
            except ValueError as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {"mode": mode, **comparison}

    @app.get("/api/profile")
    def athlete_profile() -> dict:
        with sessions() as db:
            row = db.get(AthleteProfile, account_id)
            if row is None:
                return {"profile": None, "source": None, "updated_at": None}
            return {
                "profile": row.profile_json,
                "source": row.source,
                "updated_at": utc_isoformat(row.updated_at),
            }

    @app.put("/api/profile")
    def update_athlete_profile(payload: AthleteProfileInput) -> dict:
        now = datetime.now(timezone.utc)
        with sessions.begin() as db:
            row = db.get(AthleteProfile, account_id)
            if row is None:
                row = AthleteProfile(account_id=account_id, profile_json={}, source="user_declared", updated_at=now)
                db.add(row)
            row.profile_json = payload.model_dump(mode="json")
            row.source = "user_declared"
            row.updated_at = now
        return athlete_profile()

    @app.get("/api/activities")
    def activities(
        offset: int = Query(default=0, ge=0),
        limit: int = Query(default=20, ge=1, le=100),
        sport: str | None = Query(default=None, max_length=100),
        search: str | None = Query(default=None, max_length=100),
        from_date: date | None = None,
        to_date: date | None = None,
    ) -> dict:
        if from_date and to_date and from_date > to_date:
            raise HTTPException(status_code=422, detail="La fecha inicial supera la fecha final")
        with sessions() as db:
            filters = [Activity.account_id == account_id]
            if sport:
                filters.append(Activity.sport == sport)
            if search:
                filters.append(Activity.name.contains(search, autoescape=True))
            if from_date:
                filters.append(Activity.local_date >= from_date)
            if to_date:
                filters.append(Activity.local_date <= to_date)
            total = db.scalar(select(func.count()).select_from(Activity).where(*filters)) or 0
            rows = db.scalars(
                select(Activity).where(*filters).order_by(Activity.start_utc.desc(), Activity.id.desc())
                .offset(offset).limit(limit)
            ).all()
            return {
                "mode": mode, "source": "synthetic" if mode == "demo" else "garmin",
                "total": total, "offset": offset, "limit": limit,
                "activities": [activity_dict(row) for row in rows],
            }

    @app.get("/api/activities/{activity_id}")
    def activity_detail(activity_id: str) -> dict:
        with sessions() as db:
            row = db.scalar(select(Activity).where(
                Activity.account_id == account_id, Activity.external_id == activity_id,
            ))
            if row is None:
                raise HTTPException(status_code=404, detail="Actividad no encontrada")
            source = row.source_json or {}
            detail = activity_dict(row)
            detail["metrics"] = {
                key: value if isinstance(value, (int, float)) and not isinstance(value, bool) else None
                for key, value in {
                    "moving_duration_seconds": source.get("moving_duration_seconds"),
                    "avg_hr_bpm": source.get("avg_hr_bpm"),
                    "max_hr_bpm": source.get("max_hr_bpm"),
                    "calories": source.get("calories"),
                }.items()
            }
            detail["detail_status"] = (
                "unloaded" if row.detail_loaded_at is None else "empty" if row.detail_json is None else "loaded"
            )
            detail["detail_loaded_at"] = utc_isoformat(row.detail_loaded_at)
            detail["detail"] = row.detail_json
            detail["splits_status"] = (
                "unloaded" if row.splits_loaded_at is None else "empty" if row.splits_json is None else "loaded"
            )
            detail["splits_loaded_at"] = utc_isoformat(row.splits_loaded_at)
            detail["splits"] = row.splits_json
            detail["power_status"] = power_status(row)
            detail["power_loaded_at"] = utc_isoformat(row.power_loaded_at) if power_status(row) != "unloaded" else None
            detail["power_summary"] = (
                {key: value for key, value in row.power_json.items() if key not in {"samples", "mapping_hash"}}
                if power_status(row) in {"loaded", "empty"} and row.power_json is not None else None
            )
            series_cache = row.series_json or {}
            detail["series_status"] = "unloaded" if row.series_loaded_at is None else series_cache.get("status", "empty")
            detail["series_loaded_at"] = utc_isoformat(row.series_loaded_at) if row.series_loaded_at else None
            detail["series_summary"] = (
                {
                    "source": series_cache.get("source"),
                    "record_count": series_cache.get("record_count"),
                    "metrics": {
                        key: {name: value for name, value in metric.items() if name != "samples"}
                        for key, metric in (series_cache.get("metrics") or {}).items()
                    },
                } if row.series_loaded_at is not None else None
            )
            return {"mode": mode, "activity": detail}

    @app.post("/api/activities/{activity_id}/detail-sync")
    async def sync_activity_detail(activity_id: str) -> dict:
        # Serialize same-process requests so two clicks cannot issue duplicate reads.
        async with detail_sync_lock:
            with sessions() as db:
                row = db.scalar(select(Activity).where(
                    Activity.account_id == account_id, Activity.external_id == activity_id,
                ))
                if row is None:
                    raise HTTPException(status_code=404, detail="Actividad no encontrada")
                if row.detail_loaded_at is not None:
                    return activity_detail(activity_id)
            if mcp_start_task is not None:
                await mcp_start_task
            try:
                upstream = await gateway.get_activity(activity_id)
                curated = None if upstream is None else curate_activity_detail(upstream, activity_id)
            except GarminUnavailable as exc:
                raise HTTPException(status_code=503, detail=str(exc)) from exc
            with sessions.begin() as db:
                row = db.scalar(select(Activity).where(
                    Activity.account_id == account_id, Activity.external_id == activity_id,
                ))
                if row is None:
                    raise HTTPException(status_code=404, detail="Actividad no encontrada")
                if row.detail_loaded_at is None:
                    row.detail_json = curated
                    row.detail_loaded_at = datetime.now(timezone.utc)
        return activity_detail(activity_id)

    @app.post("/api/activities/{activity_id}/splits-sync")
    async def sync_activity_splits(activity_id: str) -> dict:
        async with splits_sync_lock:
            with sessions() as db:
                row = db.scalar(select(Activity).where(
                    Activity.account_id == account_id, Activity.external_id == activity_id,
                ))
                if row is None:
                    raise HTTPException(status_code=404, detail="Actividad no encontrada")
                if row.splits_loaded_at is not None:
                    return activity_detail(activity_id)
            if mcp_start_task is not None:
                await mcp_start_task
            try:
                upstream = await gateway.get_activity_splits(activity_id)
                curated = None if upstream is None else curate_activity_splits(upstream, activity_id)
            except GarminUnavailable as exc:
                raise HTTPException(status_code=503, detail=str(exc)) from exc
            with sessions.begin() as db:
                row = db.scalar(select(Activity).where(
                    Activity.account_id == account_id, Activity.external_id == activity_id,
                ))
                if row is None:
                    raise HTTPException(status_code=404, detail="Actividad no encontrada")
                if row.splits_loaded_at is None:
                    row.splits_json = curated
                    row.splits_loaded_at = datetime.now(timezone.utc)
        return activity_detail(activity_id)

    @app.get("/api/activities/{activity_id}/power")
    def activity_power(activity_id: str) -> dict:
        return power_response(activity_id)

    @app.post("/api/activities/{activity_id}/power-sync")
    async def sync_activity_power(activity_id: str) -> dict:
        async with power_sync_lock:
            with sessions() as db:
                row = db.scalar(select(Activity).where(
                    Activity.account_id == account_id, Activity.external_id == activity_id,
                ))
                if row is None:
                    raise HTTPException(status_code=404, detail="Actividad no encontrada")
                if not cycling(row):
                    raise HTTPException(status_code=409, detail="Serie de potencia disponible solo para ciclismo")
                if power_status(row) != "unloaded":
                    return power_response(activity_id)
            if mcp_start_task is not None:
                await mcp_start_task
            try:
                collector = PowerCollector(activity_id, power_fields)
                offset = 0
                while True:
                    page = await gateway.get_activity_fit_records(activity_id, offset, PAGE_LIMIT)
                    if page is None:
                        curated = empty_power_result(power_fields)
                        break
                    next_offset = collector.add_page(page)
                    if next_offset is None:
                        curated = collector.result()
                        break
                    offset = next_offset
            except GarminUnavailable as exc:
                raise HTTPException(status_code=503, detail=str(exc)) from exc
            with sessions.begin() as db:
                row = db.scalar(select(Activity).where(
                    Activity.account_id == account_id, Activity.external_id == activity_id,
                ))
                if row is None:
                    raise HTTPException(status_code=404, detail="Actividad no encontrada")
                if power_status(row) == "unloaded":
                    row.power_json = curated
                    row.power_loaded_at = datetime.now(timezone.utc)
        return power_response(activity_id)

    @app.get("/api/activities/{activity_id}/series")
    def activity_series(activity_id: str) -> dict:
        return activity_series_response(activity_id)

    @app.post("/api/activities/{activity_id}/series-sync")
    async def sync_activity_series(activity_id: str) -> dict:
        async with series_sync_lock:
            with sessions() as db:
                row = db.scalar(select(Activity).where(
                    Activity.account_id == account_id, Activity.external_id == activity_id,
                ))
                if row is None:
                    raise HTTPException(status_code=404, detail="Actividad no encontrada")
                if row.series_loaded_at is not None:
                    return activity_series_response(activity_id)
            if mcp_start_task is not None:
                await mcp_start_task
            try:
                collector = ActivitySeriesCollector(activity_id)
                offset = 0
                while True:
                    page = await gateway.get_activity_fit_messages(activity_id, offset, SERIES_PAGE_LIMIT)
                    if page is None:
                        curated = collector.result()
                        break
                    next_offset = collector.add_page(page)
                    if next_offset is None:
                        curated = collector.result()
                        break
                    offset = next_offset
            except GarminUnavailable as exc:
                raise HTTPException(status_code=503, detail=str(exc)) from exc
            with sessions.begin() as db:
                row = db.scalar(select(Activity).where(
                    Activity.account_id == account_id, Activity.external_id == activity_id,
                ))
                if row is None:
                    raise HTTPException(status_code=404, detail="Actividad no encontrada")
                if row.series_loaded_at is None:
                    row.series_json = curated
                    row.series_loaded_at = datetime.now(timezone.utc)
        return activity_series_response(activity_id)

    @app.post("/api/sync", status_code=202)
    async def start_sync() -> dict:
        try:
            job_id = sync.create_or_resume()
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        launch(job_id)
        today = datetime.now(sync.zone).date()
        with sessions() as db:
            unfinished = db.scalar(select(RecoverySyncJob).where(
                RecoverySyncJob.account_id == account_id,
                RecoverySyncJob.status.in_(("partial", "needs_auth")),
            ).order_by(RecoverySyncJob.created_at.desc()))
            last_recovery_end = db.scalar(select(RecoverySyncJob.end_date).where(
                RecoverySyncJob.account_id == account_id,
                RecoverySyncJob.status == "succeeded",
            ).order_by(RecoverySyncJob.end_date.desc()).limit(1))
        if unfinished is not None:
            recovery_start, recovery_end = unfinished.start_date, unfinished.end_date
        elif last_recovery_end is not None:
            recovery_start = min(last_recovery_end - timedelta(days=6), today - timedelta(days=6))
            recovery_end = min(today, recovery_start + timedelta(days=89))
        else:
            recovery_start = today - timedelta(days=89)
            recovery_end = today
        recovery_job_id = recovery_sync.create_or_resume(recovery_start, recovery_end)
        launch_recovery(recovery_job_id)
        with sessions() as db:
            return {**job_dict(db.get(SyncJob, job_id)), "recovery_job_id": recovery_job_id}

    @app.post("/api/sync/history", status_code=202)
    async def start_history_sync() -> dict:
        try:
            job_id = sync.create_or_resume(full_history=True)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        launch(job_id)
        with sessions() as db:
            return job_dict(db.get(SyncJob, job_id))

    @app.get("/api/sync/{job_id}")
    def sync_status(job_id: str) -> dict:
        with sessions() as db:
            job = db.get(SyncJob, job_id)
            if job is None or job.account_id != account_id:
                raise HTTPException(status_code=404, detail="Sincronización no encontrada")
            return job_dict(job)

    @app.post("/api/recovery/sync", status_code=202)
    async def start_recovery_sync(start_date: date, end_date: date) -> dict:
        try:
            job_id = recovery_sync.create_or_resume(start_date, end_date)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        launch_recovery(job_id)
        with sessions() as db:
            return recovery_job_dict(db.get(RecoverySyncJob, job_id))

    @app.post("/api/recovery/sync/older", status_code=202)
    async def start_older_recovery_sync(earliest_date: date | None = None):
        with sessions() as db:
            floor = earliest_date or db.scalar(select(func.min(Activity.local_date)).where(
                Activity.account_id == account_id,
            ))
        if floor is None:
            raise HTTPException(status_code=409, detail="Sincroniza actividades con fecha o indica earliest_date")
        if floor > datetime.now(sync.zone).date():
            raise HTTPException(status_code=422, detail="La fecha inicial no puede ser futura")
        try:
            job_id = recovery_sync.create_older_window(floor)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        if job_id is None:
            return JSONResponse(status_code=200, content={"id": None, "status": "complete"})
        launch_recovery(job_id)
        with sessions() as db:
            return recovery_job_dict(db.get(RecoverySyncJob, job_id))

    @app.get("/api/recovery/sync/{job_id}")
    def recovery_sync_status(job_id: str) -> dict:
        with sessions() as db:
            job = db.get(RecoverySyncJob, job_id)
            if job is None or job.account_id != account_id:
                raise HTTPException(status_code=404, detail="Sincronización no encontrada")
            return recovery_job_dict(job)

    @app.get("/api/recovery")
    def recovery(start_date: date, end_date: date) -> dict:
        if start_date > end_date or (end_date - start_date).days >= MAX_RANGE_DAYS:
            raise HTTPException(status_code=422, detail="El rango de recuperación debe tener entre 1 y 31 días")
        with sessions() as db:
            rows = db.scalars(select(DailyMetric).where(
                DailyMetric.account_id == account_id,
                DailyMetric.local_date >= start_date,
                DailyMetric.local_date <= end_date,
            ).order_by(DailyMetric.local_date)).all()
            by_date: dict[str, dict] = {}
            for row in rows:
                day = row.local_date.isoformat()
                by_date.setdefault(day, {})[row.metric_type] = {
                    "value": row.value, "unit": row.unit, "source": row.source,
                }
            days = []
            for offset in range((end_date - start_date).days + 1):
                day = (start_date + timedelta(days=offset)).isoformat()
                days.append({"date": day, "metrics": by_date.get(day, {})})
            return {
                "mode": mode, "start_date": start_date.isoformat(), "end_date": end_date.isoformat(),
                "days_with_data": sum(bool(day["metrics"]) for day in days), "days": days,
            }

    @app.get("/api/recovery/recent")
    def recent_recovery(days: int = Query(default=7, ge=1, le=MAX_RANGE_DAYS)) -> dict:
        today = datetime.now(sync.zone).date()
        return recovery(today - timedelta(days=days - 1), today)

    return app


app = create_app()
