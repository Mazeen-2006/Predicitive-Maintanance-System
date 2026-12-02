"""Shared notifications routes (bell badge partial and full notifications list)."""

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app import sql_queries
from app.db import supervisor_conn, technician_conn
from app.security import flash, get_current_user, require_user, verify_csrf
from app.templating import base_context, templates

router = APIRouter()


def _conn_for_user(user: dict):
    """Open the DB connection matching the user's role so v_my_notifications filters by DB user."""
    if user["role"] == "supervisor":
        return supervisor_conn()
    return technician_conn(user["username"])


@router.get("/notifications")
def notifications_page(request: Request):
    user = require_user(request)
    with _conn_for_user(user) as conn:
        with conn.cursor() as cur:
            cur.execute(sql_queries.GET_MY_NOTIFICATIONS)
            items = cur.fetchall()

            for item in items:
                item["target_url"] = None
                if item["kind"] == "low_stock" and user["role"] == "supervisor":
                    item["target_url"] = "/inventory"
                elif item["alert_id"]:
                    if user["role"] == "supervisor":
                        item["target_url"] = f"/alerts/{item['alert_id']}"
                    else:
                        cur.execute(sql_queries.GET_MY_JOB_BY_ALERT, (item["alert_id"],))
                        job = cur.fetchone()
                        if job:
                            item["target_url"] = f"/tech/jobs/{job['schedule_id']}"

    return templates.TemplateResponse(
        request,
        "notifications.html",
        base_context(request, notifications=items, page_title="Notifications"),
    )


@router.get("/notifications/badge", response_class=HTMLResponse)
def notifications_badge(request: Request, mode: str = "bell"):
    user = get_current_user(request)
    if not user:
        return HTMLResponse("")
    with _conn_for_user(user) as conn:
        with conn.cursor() as cur:
            cur.execute(sql_queries.COUNT_MY_UNREAD_NOTIFICATIONS)
            row = cur.fetchone()
    unread = int(row["unread_count"]) if row else 0
    if mode == "tab":
        return HTMLResponse(f'<span class="tab-badge">{unread}</span>' if unread > 0 else "")
    return templates.TemplateResponse(
        request,
        "partials/notif_badge.html",
        {"request": request, "unread_count": unread},
    )


@router.post("/notifications/{notification_id}/read")
def mark_notification_read(
    request: Request,
    notification_id: int,
    csrf_token: str = Form(...),
):
    user = require_user(request)
    verify_csrf(request, csrf_token)
    with _conn_for_user(user) as conn:
        with conn.cursor() as cur:
            cur.execute(sql_queries.CALL_MARK_NOTIFICATION_READ, (notification_id,))
    return RedirectResponse(url="/notifications", status_code=303)


@router.post("/notifications/read-all")
def mark_all_notifications_read(request: Request, csrf_token: str = Form(...)):
    user = require_user(request)
    verify_csrf(request, csrf_token)
    with _conn_for_user(user) as conn:
        with conn.cursor() as cur:
            cur.execute(sql_queries.CALL_MARK_ALL_NOTIFICATIONS_READ)
    flash(request, "All notifications marked as read.", "success")
    return RedirectResponse(url="/notifications", status_code=303)
