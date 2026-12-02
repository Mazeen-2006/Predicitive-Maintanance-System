"""Technician routes (mobile-first, row-level security enforced via technician DB login)."""

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
import pymysql

from app import mongo_queries, sql_queries
from app.db import service_conn, technician_conn
from app.security import flash, require_role, verify_csrf
from app.templating import base_context, templates

router = APIRouter(prefix="/tech")

VALID_OUTCOMES = {
    "fault_confirmed": "Fault confirmed and fixed",
    "no_fault_found": "No fault found",
    "failed_already": "Machine had already failed",
}


@router.get("")
def tech_jobs(request: Request):
    user = require_role(request, "technician")
    with technician_conn(user["username"]) as conn:
        with conn.cursor() as cur:
            cur.execute(sql_queries.GET_TECH_ACTIVE_JOBS)
            jobs = cur.fetchall()
    with service_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql_queries.GET_TECH_PROFILE, (user["username"],))
            profile = cur.fetchone()
    return templates.TemplateResponse(
        request,
        "technician/jobs.html",
        base_context(request, jobs=jobs, profile=profile, page_title="My jobs"),
    )


@router.get("/jobs/{schedule_id}")
def tech_job_detail(request: Request, schedule_id: int):
    user = require_role(request, "technician")
    # Row-level security: v_my_jobs only returns rows owned by this DB user.
    with technician_conn(user["username"]) as conn:
        with conn.cursor() as cur:
            cur.execute(sql_queries.GET_TECH_JOB_DETAIL, (schedule_id,))
            job = cur.fetchone()

    if not job:
        raise HTTPException(status_code=404, detail="Job not found or not assigned to you.")

    # Only after confirming the job belongs to this technician, fetch read-only machine context.
    explanation = mongo_queries.get_prediction_explanation(
        job["mongo_prediction_id"], positive_only=True, limit=5
    )
    sensor_trend = mongo_queries.get_machine_sensor_trend(job["machine_id"], days=3)

    with service_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql_queries.GET_MACHINE_MAINTENANCE_HISTORY, (job["machine_id"],))
            history = cur.fetchall()

    return templates.TemplateResponse(
        request,
        "technician/job_detail.html",
        base_context(
            request,
            job=job,
            explanation=explanation,
            sensor_trend=sensor_trend,
            history=history,
            outcomes=VALID_OUTCOMES,
            page_title=f"Job #{job['schedule_id']} — Machine {job['machine_id']}",
        ),
    )


@router.get("/jobs/{schedule_id}/print")
def tech_job_print(request: Request, schedule_id: int):
    user = require_role(request, "technician")
    with technician_conn(user["username"]) as conn:
        with conn.cursor() as cur:
            cur.execute(sql_queries.GET_TECH_JOB_DETAIL, (schedule_id,))
            job = cur.fetchone()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found or not assigned to you.")
    explanation = mongo_queries.get_prediction_explanation(
        job["mongo_prediction_id"], positive_only=True, limit=5
    )
    return templates.TemplateResponse(
        request,
        "technician/job_print.html",
        base_context(
            request,
            job=job,
            explanation=explanation,
            outcomes=VALID_OUTCOMES,
            page_title=f"Work Order #{job['schedule_id']}",
        ),
    )


@router.post("/jobs/{schedule_id}/start")
def tech_start_job(request: Request, schedule_id: int, csrf_token: str = Form(...)):
    user = require_role(request, "technician")
    verify_csrf(request, csrf_token)
    try:
        with technician_conn(user["username"]) as conn:
            with conn.cursor() as cur:
                cur.execute(sql_queries.CALL_START_JOB, (schedule_id,))
        flash(request, "Job started. Safe work!", "success")
    except pymysql.MySQLError as exc:
        msg = exc.args[1] if len(exc.args) > 1 else "Could not start job."
        flash(request, msg, "error")
    return RedirectResponse(url=f"/tech/jobs/{schedule_id}", status_code=303)


@router.post("/jobs/{schedule_id}/complete")
def tech_complete_job(
    request: Request,
    schedule_id: int,
    outcome: str = Form(...),
    notes: str = Form(""),
    csrf_token: str = Form(...),
):
    user = require_role(request, "technician")
    verify_csrf(request, csrf_token)

    if outcome not in VALID_OUTCOMES:
        flash(request, "Please choose a valid outcome.", "error")
        return RedirectResponse(url=f"/tech/jobs/{schedule_id}", status_code=303)

    clean_notes = notes.strip() or None
    try:
        with technician_conn(user["username"]) as conn:
            with conn.cursor() as cur:
                cur.execute(sql_queries.CALL_COMPLETE_JOB, (schedule_id, outcome, clean_notes))
        flash(request, "Job completed and logged.", "success")
    except pymysql.MySQLError as exc:
        msg = exc.args[1] if len(exc.args) > 1 else "Could not complete job."
        flash(request, msg, "error")
    return RedirectResponse(url=f"/tech/jobs/{schedule_id}", status_code=303)


@router.get("/history")
def tech_history(request: Request):
    user = require_role(request, "technician")
    with technician_conn(user["username"]) as conn:
        with conn.cursor() as cur:
            cur.execute(sql_queries.GET_TECH_COMPLETED_JOBS)
            jobs = cur.fetchall()
    return templates.TemplateResponse(
        request,
        "technician/history.html",
        base_context(request, jobs=jobs, outcomes=VALID_OUTCOMES, page_title="Job history"),
    )


@router.get("/profile")
def tech_profile(request: Request):
    user = require_role(request, "technician")
    with service_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql_queries.GET_TECH_PROFILE, (user["username"],))
            profile = cur.fetchone()
            cur.execute(sql_queries.GET_TECH_SKILLS, (user["username"],))
            skills = cur.fetchall()
    return templates.TemplateResponse(
        request,
        "technician/profile.html",
        base_context(request, profile=profile, skills=skills, page_title="My profile"),
    )
