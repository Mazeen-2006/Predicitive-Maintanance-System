"""Supervisor routes covering Phase 2 (operations) and Phase 3 (insight & analytics)."""

from fastapi import APIRouter, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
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

    return templates.TemplateResponse(
        request,
        "supervisor/overview.html",
        base_context(
            request,
            kpis=kpis,
            fleet=fleet,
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
def schedule_page(request: Request, status: str = Query("")):
    require_role(request, "supervisor")
    with supervisor_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql_queries.GET_SCHEDULE_FILTERED, (status, status))
            rows = cur.fetchall()
    return templates.TemplateResponse(
        request,
        "supervisor/schedule.html",
        base_context(request, jobs=rows, status_filter=status, page_title="Schedule"),
    )


@router.get("/technicians")
def technicians_page(request: Request):
    require_role(request, "supervisor")
    with supervisor_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql_queries.GET_TECHNICIANS_SUMMARY)
            techs = cur.fetchall()
    return templates.TemplateResponse(
        request,
        "supervisor/technicians.html",
        base_context(request, technicians=techs, page_title="Technicians"),
    )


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
            b1=b1,
            b2=b2,
            b3=b3,
            b4=b4,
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
