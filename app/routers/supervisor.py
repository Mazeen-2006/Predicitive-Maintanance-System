"""Supervisor routes covering Phase 2 (operations) and Phase 3 (insight & analytics)."""

import csv
from datetime import date, datetime, timedelta
import io
import time
from fastapi import APIRouter, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse
import pymysql

from app import mongo_queries, sql_queries, worker
from app.db import mongo, service_conn, supervisor_conn
from app.security import flash, require_role, verify_csrf
from app.templating import base_context, templates

router = APIRouter()


@router.get("/supervisor")
def supervisor_overview(
    request: Request,
    sort: str = Query("risk", pattern="^(risk|machine|open_alerts)$"),
    order: str = Query("desc", pattern="^(asc|desc)$"),
):
    require_role(request, "supervisor")
    with supervisor_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql_queries.GET_SUPERVISOR_KPIS)
            kpis = cur.fetchone()
            cur.execute(sql_queries.GET_MACHINE_OVERVIEW_ALL)
            machines = cur.fetchall()
            cur.execute(sql_queries.GET_LIVE_OPEN_ALERTS)
            live_alerts = cur.fetchall()

    latest_preds, as_of = mongo_queries.get_latest_predictions_by_machine()

    fleet = []
    for m in machines:
        pred = latest_preds.get(m["machine_id"], {})
        risk = float(pred["risk_score"]) if pred.get("risk_score") is not None else 0.0
        thresh = float(m["computed_threshold"])
        fleet.append(
            {
                "machine_id": m["machine_id"],
                "model": m["model"],
                "age": m["age"],
                "threshold": thresh,
                "open_alerts": m["open_alerts"],
                "last_maintenance": m["last_maintenance"],
                "risk_score": risk,
                "top_component": pred.get("top_component"),
                "flagged": risk >= thresh,
            }
        )

    reverse = order == "desc"
    if sort == "machine":
        fleet.sort(key=lambda r: r["machine_id"], reverse=reverse)
    elif sort == "open_alerts":
        fleet.sort(key=lambda r: (r["open_alerts"], r["risk_score"]), reverse=reverse)
    else:
        fleet.sort(key=lambda r: r["risk_score"], reverse=reverse)

    heatmap = []
    for m in sorted(fleet, key=lambda r: r["machine_id"]):
        if m["flagged"]:
            level = "high"
        elif m["risk_score"] >= m["threshold"] * 0.6:
            level = "medium"
        else:
            level = "low"
        heatmap.append({**m, "level": level})

    return templates.TemplateResponse(
        request,
        "supervisor/overview.html",
        base_context(
            request,
            kpis=kpis,
            fleet=fleet,
            heatmap=heatmap,
            live_alerts=live_alerts,
            as_of=as_of,
            sort=sort,
            order=order,
            page_title="Supervisor Overview",
        ),
    )


@router.get("/supervisor/alert-feed", response_class=HTMLResponse)
def supervisor_alert_feed(request: Request):
    require_role(request, "supervisor")
    with supervisor_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql_queries.GET_LIVE_OPEN_ALERTS)
            live_alerts = cur.fetchall()
    return templates.TemplateResponse(
        request,
        "partials/live_alerts.html",
        {"request": request, "live_alerts": live_alerts},
    )


@router.get("/machines")
def machines_list(request: Request, model: str = Query(""), q: str = Query("")):
    require_role(request, "supervisor")
    with supervisor_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql_queries.GET_MACHINE_OVERVIEW_ALL)
            machines = cur.fetchall()

    latest_preds, as_of = mongo_queries.get_latest_predictions_by_machine()
    clean_q = q.strip()
    rows = []
    models_set = sorted({m["model"] for m in machines})
    for m in machines:
        if model and m["model"] != model:
            continue
        if clean_q and clean_q not in str(m["machine_id"]) and clean_q.lower() not in m["model"].lower():
            continue
        pred = latest_preds.get(m["machine_id"], {})
        risk = float(pred["risk_score"]) if pred.get("risk_score") is not None else 0.0
        rows.append(
            {
                **m,
                "risk_score": risk,
                "flagged": risk >= float(m["computed_threshold"]),
                "top_component": pred.get("top_component"),
            }
        )

    return templates.TemplateResponse(
        request,
        "supervisor/machines.html",
        base_context(
            request,
            machines=rows,
            models_list=models_set,
            model_filter=model,
            q=clean_q,
            as_of=as_of,
            page_title="Machines",
        ),
    )


@router.get("/machines/{machine_id}")
def machine_detail(request: Request, machine_id: int):
    require_role(request, "supervisor")
    with supervisor_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql_queries.GET_MACHINE_DETAIL, (machine_id,))
            machine = cur.fetchone()
            if not machine:
                raise HTTPException(status_code=404, detail="Machine not found.")
            cur.execute(sql_queries.GET_MACHINE_OPEN_ALERTS, (machine_id,))
            open_alerts = cur.fetchall()
            cur.execute(sql_queries.GET_MACHINE_MAINTENANCE_HISTORY, (machine_id,))
            history = cur.fetchall()

    risk_history = mongo_queries.get_machine_risk_history(machine_id, days=14)
    sensor_trend = mongo_queries.get_machine_sensor_trend(machine_id, days=7)
    error_counts = mongo_queries.get_machine_error_counts(machine_id, days=30)

    return templates.TemplateResponse(
        request,
        "supervisor/machine_detail.html",
        base_context(
            request,
            machine=machine,
            open_alerts=open_alerts,
            history=history,
            risk_history=risk_history,
            sensor_trend=sensor_trend,
            error_counts=error_counts,
            as_of=sensor_trend.get("as_of") or risk_history.get("as_of"),
            page_title=f"Machine #{machine_id}",
        ),
    )


@router.get("/alerts")
def alerts_list(
    request: Request,
    status: str = Query(""),
    machine_id: str = Query(""),
    date_from: str = Query(""),
    date_to: str = Query(""),
):
    require_role(request, "supervisor")
    mid = int(machine_id) if machine_id.strip().isdigit() else None
    d_from = date_from.strip() or None
    d_to = date_to.strip() or None
    with supervisor_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                sql_queries.GET_ALERTS_FILTERED,
                (status, status, mid, mid, d_from, d_from, d_to, d_to),
            )
            alerts = cur.fetchall()

    return templates.TemplateResponse(
        request,
        "supervisor/alerts.html",
        base_context(
            request,
            alerts=alerts,
            status_filter=status,
            machine_filter=machine_id,
            date_from=date_from,
            date_to=date_to,
            page_title="Alerts",
        ),
    )


@router.get("/alerts/export")
def alerts_export_csv(
    request: Request,
    status: str = Query(""),
    machine_id: str = Query(""),
    date_from: str = Query(""),
    date_to: str = Query(""),
):
    require_role(request, "supervisor")
    mid = int(machine_id) if machine_id.strip().isdigit() else None
    d_from = date_from.strip() or None
    d_to = date_to.strip() or None
    with supervisor_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                sql_queries.GET_ALERTS_FILTERED,
                (status, status, mid, mid, d_from, d_from, d_to, d_to),
            )
            rows = cur.fetchall()
    return _csv_response(
        "alerts.csv",
        ["alert_id", "machine_id", "model", "likely_component_id", "risk_score", "status", "technician_name", "created_at"],
        rows,
    )


@router.get("/alerts/{alert_id}")
def alert_detail(request: Request, alert_id: int):
    require_role(request, "supervisor")
    with supervisor_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql_queries.GET_ALERT_DETAIL, (alert_id,))
            alert = cur.fetchone()
            if not alert:
                raise HTTPException(status_code=404, detail="Alert not found.")
            cur.execute(sql_queries.GET_ALERT_AUDIT_TIMELINE, (alert_id,))
            timeline = cur.fetchall()

    explanation = mongo_queries.get_prediction_explanation(
        alert["mongo_prediction_id"], positive_only=False, limit=8
    )

    return templates.TemplateResponse(
        request,
        "supervisor/alert_detail.html",
        base_context(
            request,
            alert=alert,
            timeline=timeline,
            explanation=explanation,
            page_title=f"Alert #{alert_id}",
        ),
    )


@router.post("/alerts/{alert_id}/acknowledge")
def alert_acknowledge(request: Request, alert_id: int, csrf_token: str = Form(...)):
    user = require_role(request, "supervisor")
    verify_csrf(request, csrf_token)
    with supervisor_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql_queries.ACKNOWLEDGE_ALERT, (user["user_id"], alert_id))
            if cur.rowcount > 0:
                flash(request, f"Alert #{alert_id} acknowledged.", "success")
            else:
                flash(request, "Alert could not be acknowledged (it may no longer be open).", "info")
    return RedirectResponse(url=f"/alerts/{alert_id}", status_code=303)


@router.post("/alerts/{alert_id}/book")
def alert_book(request: Request, alert_id: int, csrf_token: str = Form(...)):
    require_role(request, "supervisor")
    verify_csrf(request, csrf_token)
    with supervisor_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql_queries.CALL_BOOK_MAINTENANCE, (alert_id,))
            cur.execute(sql_queries.SELECT_BOOK_RESULT)
            row = cur.fetchone()
    res_text = (row or {}).get("res") or "ERROR: no result"
    worker.worker_state["last_results"][alert_id] = res_text
    category = "success" if res_text.startswith("BOOKED") else "error"
    flash(request, res_text, category)
    return RedirectResponse(url=f"/alerts/{alert_id}", status_code=303)


@router.get("/allocation")
def allocation_board(request: Request):
    require_role(request, "supervisor")
    with supervisor_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql_queries.GET_ALLOCATION_WAITING)
            waiting = cur.fetchall()
            cur.execute(sql_queries.GET_ALLOCATION_ACTIVE)
            active = cur.fetchall()
            cur.execute(sql_queries.GET_ALLOCATION_COMPLETED)
            completed = cur.fetchall()
            cur.execute(sql_queries.GET_TECHNICIANS_SUMMARY)
            technicians = cur.fetchall()

    return templates.TemplateResponse(
        request,
        "supervisor/allocation.html",
        base_context(
            request,
            waiting=waiting,
            active=active,
            completed=completed,
            technicians=technicians,
            worker_state=worker.worker_state,
            page_title="Allocation Board",
        ),
    )


@router.post("/allocation/run")
def allocation_run_now(request: Request, csrf_token: str = Form(...)):
    require_role(request, "supervisor")
    verify_csrf(request, csrf_token)
    attempted, booked = worker.run_allocation_cycle()
    flash(request, f"Allocation run complete: {booked} booked out of {attempted} waiting alert(s).", "info")
    return RedirectResponse(url="/allocation", status_code=303)


@router.post("/allocation/toggle")
def allocation_toggle_worker(request: Request, csrf_token: str = Form(...)):
    require_role(request, "supervisor")
    verify_csrf(request, csrf_token)
    worker.worker_state["enabled"] = not worker.worker_state["enabled"]
    state_label = "enabled" if worker.worker_state["enabled"] else "paused"
    flash(request, f"Automatic background allocation is now {state_label}.", "info")
    return RedirectResponse(url="/allocation", status_code=303)


@router.get("/schedule")
def schedule_page(
    request: Request,
    status: str = Query(""),
    week: str = Query(""),
):
    require_role(request, "supervisor")
    with supervisor_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql_queries.GET_SCHEDULE_FILTERED, (status, status))
            rows = cur.fetchall()
            cur.execute(sql_queries.GET_TECHNICIANS_SUMMARY)
            technicians = cur.fetchall()

            base_day = None
            if week.strip():
                try:
                    base_day = date.fromisoformat(week.strip())
                except ValueError:
                    base_day = None
            if base_day is None:
                cur.execute(sql_queries.GET_LATEST_SCHEDULE_DATE)
                latest_row = cur.fetchone()
                base_day = (latest_row or {}).get("latest_day") or date.today()

            week_start = base_day - timedelta(days=base_day.weekday())
            week_end = week_start + timedelta(days=7)
            cur.execute(sql_queries.GET_SCHEDULE_WEEK, (week_start, week_end))
            week_jobs = cur.fetchall()

    days = [week_start + timedelta(days=i) for i in range(7)]
    grid: dict[str, dict[str, list[dict]]] = {}
    for t in technicians:
        grid[t["username"]] = {d.isoformat(): [] for d in days}
    for j in week_jobs:
        d_key = j["scheduled_start"].date().isoformat()
        if j["technician"] in grid and d_key in grid[j["technician"]]:
            grid[j["technician"]][d_key].append(j)

    return templates.TemplateResponse(
        request,
        "supervisor/schedule.html",
        base_context(
            request,
            jobs=rows,
            status_filter=status,
            technicians=technicians,
            days=days,
            grid=grid,
            week_start=week_start.isoformat(),
            prev_week=(week_start - timedelta(days=7)).isoformat(),
            next_week=(week_start + timedelta(days=7)).isoformat(),
            page_title="Schedule",
        ),
    )


@router.get("/technicians")
def technicians_page(request: Request):
    require_role(request, "supervisor")
    with supervisor_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql_queries.GET_TECHNICIANS_SUMMARY)
            techs = cur.fetchall()
            cur.execute(sql_queries.GET_ALL_COMPONENTS)
            components = cur.fetchall()
            cur.execute(sql_queries.GET_TECH_SKILL_PAIRS)
            pairs = cur.fetchall()

    skills_map: dict[int, set[str]] = {}
    for p in pairs:
        skills_map.setdefault(p["technician_id"], set()).add(p["component_id"])

    return templates.TemplateResponse(
        request,
        "supervisor/technicians.html",
        base_context(
            request,
            technicians=techs,
            components=components,
            skills_map=skills_map,
            page_title="Technicians",
        ),
    )


@router.post("/technicians/{user_id}/shift")
def technician_set_shift(
    request: Request,
    user_id: int,
    shift: str = Form(...),
    csrf_token: str = Form(...),
):
    require_role(request, "supervisor")
    verify_csrf(request, csrf_token)
    if shift not in ("morning", "afternoon", "night"):
        flash(request, "Invalid shift selected.", "error")
        return RedirectResponse(url="/technicians", status_code=303)
    try:
        with supervisor_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(sql_queries.CALL_SET_TECHNICIAN_SHIFT, (user_id, shift))
        flash(request, f"Shift updated to {shift}.", "success")
    except pymysql.MySQLError as exc:
        msg = exc.args[1] if len(exc.args) > 1 else str(exc)
        flash(request, msg, "error")
    return RedirectResponse(url="/technicians", status_code=303)


@router.post("/technicians/{user_id}/skills")
def technician_set_skill(
    request: Request,
    user_id: int,
    component_id: str = Form(...),
    enabled: int = Form(...),
    csrf_token: str = Form(...),
):
    require_role(request, "supervisor")
    verify_csrf(request, csrf_token)
    try:
        with supervisor_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(sql_queries.CALL_SET_TECHNICIAN_SKILL, (user_id, component_id, bool(enabled)))
        action = "granted" if enabled else "removed"
        flash(request, f"Skill {component_id} {action}.", "success")
    except pymysql.MySQLError as exc:
        msg = exc.args[1] if len(exc.args) > 1 else str(exc)
        flash(request, msg, "error")
    return RedirectResponse(url="/technicians", status_code=303)


@router.get("/inventory")
def inventory_page(request: Request):
    require_role(request, "supervisor")
    with supervisor_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql_queries.GET_INVENTORY)
            parts = cur.fetchall()
    return templates.TemplateResponse(
        request,
        "supervisor/inventory.html",
        base_context(request, parts=parts, page_title="Spare Parts Inventory"),
    )


@router.get("/inventory/ledger")
def inventory_ledger(
    request: Request,
    component_id: str = Query(""),
    reason: str = Query(""),
):
    require_role(request, "supervisor")
    with supervisor_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                sql_queries.GET_STOCK_LEDGER_FILTERED,
                (component_id, component_id, reason, reason),
            )
            movements = cur.fetchall()
            cur.execute(sql_queries.GET_STOCK_CONSUMED_BY_COMP)
            consumed_rows = cur.fetchall()
            cur.execute(sql_queries.GET_ALL_COMPONENTS)
            components = cur.fetchall()

    consumed_chart = {
        "labels": [r["component_id"] for r in consumed_rows],
        "values": [int(r["consumed_qty"]) for r in consumed_rows],
    }
    return templates.TemplateResponse(
        request,
        "supervisor/stock_ledger.html",
        base_context(
            request,
            movements=movements,
            components=components,
            consumed_chart=consumed_chart,
            component_filter=component_id,
            reason_filter=reason,
            page_title="Stock Ledger",
        ),
    )


@router.post("/inventory/{part_id}/restock")
def inventory_restock(
    request: Request,
    part_id: int,
    quantity: int = Form(...),
    csrf_token: str = Form(...),
):
    require_role(request, "supervisor")
    verify_csrf(request, csrf_token)
    if quantity < 0:
        flash(request, "Quantity cannot be negative.", "error")
        return RedirectResponse(url="/inventory", status_code=303)
    try:
        with supervisor_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(sql_queries.UPDATE_INVENTORY_QTY, (quantity, part_id))
        flash(request, f"Part #{part_id} stock updated to {quantity}.", "success")
    except pymysql.MySQLError as exc:
        flash(request, f"Could not update stock: {exc}", "error")
    return RedirectResponse(url="/inventory", status_code=303)


@router.get("/analytics")
def analytics_page(request: Request):
    require_role(request, "supervisor")
    with supervisor_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql_queries.ANALYTICS_A1_OUTCOMES)
            a1_rows = cur.fetchall()
            cur.execute(sql_queries.ANALYTICS_A2_BY_MODEL)
            a2_rows = cur.fetchall()
            cur.execute(sql_queries.ANALYTICS_A3_RESOLUTION_HOURS)
            a3_rows = cur.fetchall()
            cur.execute(sql_queries.ANALYTICS_A4_TECH_WORKLOAD)
            a4_rows = cur.fetchall()
            cur.execute(sql_queries.ANALYTICS_A5_ALERTS_PER_DAY)
            a5_rows = cur.fetchall()
            cur.execute(sql_queries.ANALYTICS_A6_LOW_STOCK)
            a6_rows = cur.fetchall()
            cur.execute(sql_queries.ANALYTICS_A7_ROLLING_ALERTS)
            a7_rows = cur.fetchall()
            cur.execute(sql_queries.ANALYTICS_A8_TECH_RANKING)
            a8_rows = cur.fetchall()
            cur.execute(sql_queries.ANALYTICS_A9_MONTHLY_COST_CTE)
            a9_rows = cur.fetchall()

    # Format A1
    a1_total = sum(r["cnt"] for r in a1_rows)
    a1_confirmed = sum(r["cnt"] for r in a1_rows if r["outcome"] == "fault_confirmed")
    a1_pct = round(100.0 * a1_confirmed / a1_total, 1) if a1_total else 0.0
    a1_chart = {
        "labels": [r["outcome"].replace("_", " ").title() for r in a1_rows],
        "values": [int(r["cnt"]) for r in a1_rows],
    }

    # Format A3 overall weighted average
    a3_total_cnt = sum(r["cnt"] for r in a3_rows)
    a3_overall = (
        round(sum(float(r["avg_hours"] or 0) * r["cnt"] for r in a3_rows) / a3_total_cnt, 2)
        if a3_total_cnt
        else 0.0
    )

    a4_chart = {
        "labels": [r["username"] for r in a4_rows],
        "values": [int(r["completed_jobs"]) for r in a4_rows],
    }
    a5_chart = {
        "labels": [str(r["day"]) for r in a5_rows],
        "values": [int(r["cnt"]) for r in a5_rows],
    }

    b1 = mongo_queries.get_analytics_b1_risk_buckets()
    b2 = mongo_queries.get_analytics_b2_rising_vibration()
    b3 = mongo_queries.get_analytics_b3_fleet_daily_sensors()
    b4 = mongo_queries.get_analytics_b4_predictions_per_day()
    b5 = mongo_queries.get_analytics_b5_sensor_facet()

    a7_chart = {
        "labels": [str(r["day"]) for r in a7_rows],
        "daily": [int(r["cnt"]) for r in a7_rows],
        "rolling": [float(r["rolling_7d_avg"]) for r in a7_rows],
    }

    return templates.TemplateResponse(
        request,
        "supervisor/analytics.html",
        base_context(
            request,
            a1_chart=a1_chart,
            a1_pct=a1_pct,
            a1_total=a1_total,
            a2_rows=a2_rows,
            a3_rows=a3_rows,
            a3_overall=a3_overall,
            a4_chart=a4_chart,
            a5_chart=a5_chart,
            a6_rows=a6_rows,
            a7_chart=a7_chart,
            a8_rows=a8_rows,
            a9_rows=a9_rows,
            b1=b1,
            b2=b2,
            b3=b3,
            b4=b4,
            b5=b5,
            as_of=b3.get("as_of") or b2.get("as_of"),
            page_title="Analytics",
        ),
    )


@router.get("/models")
def models_page(request: Request):
    require_role(request, "supervisor")
    runs = mongo_queries.get_model_runs()
    active_run = next((r for r in runs if r.get("is_active")), runs[0] if runs else None)
    chart_data = {
        "labels": [r.get("algorithm", "unknown") for r in runs],
        "pr_auc": [round(float((r.get("metrics") or {}).get("pr_auc", 0)), 4) for r in runs],
        "precision": [round(float((r.get("metrics") or {}).get("precision", 0)), 4) for r in runs],
        "recall": [round(float((r.get("metrics") or {}).get("recall", 0)), 4) for r in runs],
        "f1": [round(float((r.get("metrics") or {}).get("f1", 0)), 4) for r in runs],
    }
    return templates.TemplateResponse(
        request,
        "supervisor/models.html",
        base_context(
            request,
            runs=runs,
            active_run=active_run,
            chart_data=chart_data,
            page_title="Model Registry",
        ),
    )


@router.get("/audit")
def audit_page(request: Request, alert_id: str = Query(""), new_status: str = Query("")):
    require_role(request, "supervisor")
    aid = int(alert_id) if alert_id.strip().isdigit() else None
    with supervisor_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql_queries.GET_AUDIT_LOG_FILTERED, (aid, aid, new_status, new_status))
            rows = cur.fetchall()
    return templates.TemplateResponse(
        request,
        "supervisor/audit.html",
        base_context(
            request,
            rows=rows,
            alert_id_filter=alert_id,
            new_status_filter=new_status,
            page_title="Audit Log",
        ),
    )


@router.get("/system")
def system_page(request: Request):
    require_role(request, "supervisor")
    mysql_tables = [
        "machines",
        "components",
        "users",
        "technician_skills",
        "spare_parts_inventory",
        "alerts",
        "maintenance_schedule",
        "maintenance_log",
        "alert_audit",
        "notifications",
    ]
    mysql_counts = {}
    mysql_ok = True
    try:
        with service_conn() as conn:
            with conn.cursor() as cur:
                for tbl in mysql_tables:
                    cur.execute(f"SELECT COUNT(*) AS cnt FROM `{tbl}`")
                    mysql_counts[tbl] = cur.fetchone()["cnt"]
    except Exception:
        mysql_ok = False

    mongo_ok = True
    mongo_counts = {}
    try:
        mongo().command("ping")
        mongo_counts = mongo_queries.get_collection_counts()
    except Exception:
        mongo_ok = False

    return templates.TemplateResponse(
        request,
        "supervisor/system.html",
        base_context(
            request,
            mysql_ok=mysql_ok,
            mongo_ok=mongo_ok,
            mysql_counts=mysql_counts,
            mongo_counts=mongo_counts,
            worker_state=worker.worker_state,
            page_title="System Architecture & Health",
        ),
    )


# ===========================================================================
# Phase 3: Cost Impact (F1), SLA Tracking (F2), Alert Trace (F6)
# ===========================================================================

@router.get("/cost")
def cost_impact_page(request: Request):
    require_role(request, "supervisor")
    with supervisor_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql_queries.GET_COST_KPIS)
            kpis = cur.fetchone()
            cur.execute(sql_queries.GET_COST_BY_MODEL)
            by_model = cur.fetchall()
            cur.execute(sql_queries.GET_COST_CUMULATIVE_SERIES)
            series = cur.fetchall()
            cur.execute(sql_queries.GET_DAILY_KPI_ROWS)
            daily_kpis = cur.fetchall()

    cum_chart = {
        "labels": [str(r["day"]) for r in series],
        "daily_net": [float(r["daily_net"]) for r in series],
        "cumulative_net": [float(r["cumulative_net"]) for r in series],
    }
    return templates.TemplateResponse(
        request,
        "supervisor/cost.html",
        base_context(
            request,
            kpis=kpis,
            by_model=by_model,
            cum_chart=cum_chart,
            daily_kpis=daily_kpis,
            page_title="Cost Impact",
        ),
    )


@router.post("/cost/refresh")
def cost_refresh_daily_kpi(request: Request, csrf_token: str = Form(...)):
    require_role(request, "supervisor")
    verify_csrf(request, csrf_token)
    with supervisor_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql_queries.CALL_REFRESH_DAILY_KPI)
    flash(request, "Daily KPI summary refreshed.", "success")
    return RedirectResponse(url="/cost", status_code=303)


@router.get("/sla")
def sla_tracking_page(request: Request):
    require_role(request, "supervisor")
    with supervisor_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql_queries.GET_SLA_SUMMARY)
            summary = cur.fetchone()
            cur.execute(sql_queries.GET_SLA_BREACHED_ALERTS)
            breached = cur.fetchall()
            cur.execute(sql_queries.GET_SLA_AVG_BY_RISK_CLASS)
            by_class = cur.fetchall()

    return templates.TemplateResponse(
        request,
        "supervisor/sla.html",
        base_context(
            request,
            summary=summary,
            breached=breached,
            by_class=by_class,
            page_title="SLA Tracking",
        ),
    )


@router.get("/alerts/{alert_id}/trace")
def alert_trace_page(request: Request, alert_id: int):
    require_role(request, "supervisor")
    with supervisor_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql_queries.GET_ALERT_DETAIL, (alert_id,))
            alert = cur.fetchone()
            if not alert:
                raise HTTPException(status_code=404, detail="Alert not found.")
            cur.execute(sql_queries.GET_ALERT_AUDIT_TIMELINE, (alert_id,))
            audit_rows = cur.fetchall()
            cur.execute(sql_queries.GET_TRACE_SCHEDULE_BY_ALERT, (alert_id,))
            schedule = cur.fetchone()
            stock_rows = []
            if alert.get("likely_component_id"):
                cur.execute(sql_queries.GET_TRACE_STOCK_MOVEMENTS, (alert["likely_component_id"],))
                stock_rows = cur.fetchall()
            cur.execute(
                sql_queries.GET_TRACE_MAINT_LOG,
                (alert["machine_id"], alert.get("likely_component_id"), alert.get("likely_component_id")),
            )
            maint_rows = cur.fetchall()

    # Notifications table is restricted to service_conn; only queried after confirming alert exists
    with service_conn() as sconn:
        with sconn.cursor() as scur:
            scur.execute(sql_queries.GET_TRACE_NOTIFICATIONS, (alert_id,))
            notif_rows = scur.fetchall()

    prediction = mongo_queries.get_prediction_by_id(alert.get("mongo_prediction_id"))

    return templates.TemplateResponse(
        request,
        "supervisor/alert_trace.html",
        base_context(
            request,
            alert=alert,
            prediction=prediction,
            audit_rows=audit_rows,
            notif_rows=notif_rows,
            schedule=schedule,
            stock_rows=stock_rows,
            maint_rows=maint_rows,
            page_title=f"Alert #{alert_id} Trace",
        ),
    )


# ===========================================================================
# Phase 4: Global Search (F5), DB Lab (F7), Exports & Reports (F9)
# ===========================================================================

def _csv_response(filename: str, columns: list[str], rows: list[dict]) -> StreamingResponse:
    """Stream a list of dict rows as a downloadable CSV attachment."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(columns)
    for r in rows:
        writer.writerow([r.get(col, "") for col in columns])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/search", response_class=HTMLResponse)
def global_search(request: Request, q: str = Query("")):
    require_role(request, "supervisor")
    term = q.strip()
    if not term:
        return HTMLResponse("")
    like_term = f"%{term}%"
    with supervisor_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql_queries.SEARCH_MACHINES, (like_term, like_term))
            machines = cur.fetchall()
            cur.execute(sql_queries.SEARCH_ALERTS, (like_term, like_term, like_term))
            alerts = cur.fetchall()
            cur.execute(sql_queries.SEARCH_JOB_NOTES_FT, (term,))
            notes = cur.fetchall()

    return templates.TemplateResponse(
        request,
        "partials/search_results.html",
        {
            "request": request,
            "q": term,
            "machines": machines,
            "alerts": alerts,
            "notes": notes,
        },
    )


@router.get("/schedule/export")
def schedule_export_csv(request: Request, status: str = Query("")):
    require_role(request, "supervisor")
    with supervisor_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql_queries.GET_SCHEDULE_FILTERED, (status, status))
            rows = cur.fetchall()
    return _csv_response(
        "schedule.csv",
        ["schedule_id", "alert_id", "technician", "shift_name", "machine_id", "component", "scheduled_start", "status", "outcome"],
        rows,
    )


@router.get("/inventory/ledger/export")
def stock_ledger_export_csv(
    request: Request,
    component_id: str = Query(""),
    reason: str = Query(""),
):
    require_role(request, "supervisor")
    with supervisor_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                sql_queries.GET_STOCK_LEDGER_FILTERED,
                (component_id, component_id, reason, reason),
            )
            rows = cur.fetchall()
    return _csv_response(
        "stock_ledger.csv",
        ["movement_id", "component_id", "change_qty", "qty_after", "reason", "moved_at", "moved_by"],
        rows,
    )


@router.get("/cost/export")
def cost_export_csv(request: Request):
    require_role(request, "supervisor")
    with supervisor_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql_queries.GET_COST_EXPORT_ROWS)
            rows = cur.fetchall()
    return _csv_response(
        "cost_impact.csv",
        ["schedule_id", "alert_id", "machine_id", "machine_model", "completed_at", "outcome", "cost_avoided", "cost_wasted"],
        rows,
    )


@router.get("/technicians/export")
def technicians_export_csv(request: Request):
    require_role(request, "supervisor")
    with supervisor_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql_queries.GET_TECHNICIANS_SUMMARY)
            rows = cur.fetchall()
    return _csv_response(
        "technicians.csv",
        ["username", "shift_name", "skills", "availability_status", "jobs_completed", "pct_fault_confirmed", "avg_duration_hours"],
        rows,
    )


@router.get("/reports/daily")
def daily_report_page(request: Request):
    require_role(request, "supervisor")
    with supervisor_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql_queries.GET_DAILY_REPORT_KPI)
            kpi = cur.fetchone()
            cur.execute(sql_queries.GET_DAILY_REPORT_TOP_ALERTS)
            top_alerts = cur.fetchall()
    return templates.TemplateResponse(
        request,
        "supervisor/daily_report.html",
        base_context(
            request,
            kpi=kpi,
            top_alerts=top_alerts,
            generated_at=datetime.now(),
            page_title="Daily Maintenance Report",
        ),
    )


_LAB_MYSQL_QUERIES = {
    "open_alerts": (
        "Open alerts by status",
        "SELECT alert_id, machine_id, risk_score, status FROM alerts WHERE status IN ('open', 'acknowledged')",
    ),
    "tech_jobs": (
        "Technician jobs by status",
        "SELECT schedule_id, alert_id, scheduled_start FROM maintenance_schedule WHERE technician_id = 5 AND status = 'scheduled'",
    ),
    "stock_ledger": (
        "Stock ledger by part",
        "SELECT movement_id, change_qty, qty_after, moved_at FROM stock_movements WHERE part_id = 1 ORDER BY moved_at DESC",
    ),
    "notes_ft": (
        "Job notes full-text search",
        "SELECT schedule_id, notes FROM maintenance_schedule WHERE MATCH(notes) AGAINST ('bearing' IN NATURAL LANGUAGE MODE)",
    ),
}

_LAB_QUERY_LABELS = {
    "open_alerts": "MySQL: Open alerts by status",
    "tech_jobs": "MySQL: Technician jobs by status",
    "stock_ledger": "MySQL: Stock ledger by part",
    "notes_ft": "MySQL: Job notes full-text search",
    "mongo_telemetry": "MongoDB: Telemetry for machine #1 (1 month)",
    "mongo_predictions": "MongoDB: Latest prediction for machine #1",
}


@router.get("/lab")
def db_lab_page(request: Request, qkey: str = Query("open_alerts")):
    require_role(request, "supervisor")
    if qkey not in _LAB_QUERY_LABELS:
        qkey = "open_alerts"

    mysql_tables = [
        "machines", "components", "users", "technician_skills",
        "spare_parts_inventory", "alerts", "maintenance_schedule",
        "maintenance_log", "alert_audit", "notifications", "stock_movements", "daily_kpi",
    ]
    mysql_indexes = {}
    with service_conn() as conn:
        with conn.cursor() as cur:
            for tbl in mysql_tables:
                cur.execute(f"SHOW INDEX FROM `{tbl}`")
                mysql_indexes[tbl] = cur.fetchall()

            if qkey in _LAB_MYSQL_QUERIES:
                _, sql_text = _LAB_MYSQL_QUERIES[qkey]
                t0 = time.perf_counter()
                cur.execute(f"EXPLAIN {sql_text}")
                plan_rows = cur.fetchall()
                exec_ms = round((time.perf_counter() - t0) * 1000, 2)
                first = plan_rows[0] if plan_rows else {}
                plan_summary = {
                    "store": "MySQL",
                    "query": sql_text,
                    "index_used": first.get("key") or "FULL TABLE SCAN (NULL)",
                    "examined": first.get("rows", "—"),
                    "returned": first.get("filtered", "—"),
                    "exec_ms": exec_ms,
                    "extra": first.get("Extra", ""),
                }
            else:
                plan_summary = mongo_queries.explain_mongo_query(qkey)

    mongo_indexes = mongo_queries.get_collection_indexes()
    last_bookings = list(worker.worker_state["last_results"].items())[-10:]

    return templates.TemplateResponse(
        request,
        "supervisor/lab.html",
        base_context(
            request,
            mysql_indexes=mysql_indexes,
            mongo_indexes=mongo_indexes,
            query_options=_LAB_QUERY_LABELS,
            selected_qkey=qkey,
            plan=plan_summary,
            last_bookings=last_bookings,
            page_title="DB Lab",
        ),
    )
