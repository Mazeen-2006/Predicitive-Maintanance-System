"""Background worker for automatic maintenance allocation, escalation, and optional Telegram alerts."""

import asyncio
from datetime import datetime
import httpx

from app import config
from app.db import service_conn

worker_state = {
    "enabled": True,
    "last_run_at": None,
    "total_runs": 0,
    "bookings_made": 0,
    "last_results": {},  # alert_id -> result string
    "last_errors": [],   # recent error strings (max 10)
}

_worker_task: asyncio.Task | None = None
_stop_event: asyncio.Event | None = None


def _record_error(msg: str) -> None:
    stamp = datetime.now().strftime("%d %b %Y %H:%M:%S")
    worker_state["last_errors"].insert(0, f"[{stamp}] {msg}")
    del worker_state["last_errors"][10:]


def run_allocation_cycle() -> tuple[int, int]:
    """Attempt to book every waiting (open/acknowledged) alert that has no schedule yet."""
    attempted = 0
    booked = 0
    with service_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT a.alert_id
                FROM alerts a
                LEFT JOIN maintenance_schedule ms ON ms.alert_id = a.alert_id
                WHERE a.status IN ('open', 'acknowledged') AND ms.schedule_id IS NULL
                ORDER BY a.risk_score DESC, a.created_at ASC
                """
            )
            waiting = cur.fetchall()

            for row in waiting:
                aid = row["alert_id"]
                attempted += 1
                cur.execute("CALL book_maintenance(%s, NOW(), @r)", (aid,))
                cur.execute("SELECT @r AS res")
                res_row = cur.fetchone()
                res_text = (res_row or {}).get("res") or "ERROR: no result"
                worker_state["last_results"][aid] = res_text
                if res_text.startswith("BOOKED"):
                    booked += 1
                    worker_state["bookings_made"] += 1
    return attempted, booked


def _send_telegram_notifications() -> None:
    """Send unsent notifications to users with a telegram_chat_id when TELEGRAM_BOT_TOKEN is configured."""
    token = config.TELEGRAM_BOT_TOKEN
    if not token:
        return
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    with service_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT n.notification_id, n.message, u.telegram_chat_id
                FROM notifications n
                JOIN users u ON u.user_id = n.user_id
                WHERE n.sent_external = 0 AND u.telegram_chat_id IS NOT NULL AND u.telegram_chat_id <> ''
                ORDER BY n.created_at ASC
                LIMIT 20
                """
            )
            rows = cur.fetchall()
            for row in rows:
                try:
                    resp = httpx.post(
                        url,
                        json={"chat_id": row["telegram_chat_id"], "text": row["message"]},
                        timeout=5.0,
                    )
                    if resp.status_code == 200:
                        cur.execute(
                            "UPDATE notifications SET sent_external = 1 WHERE notification_id = %s",
                            (row["notification_id"],),
                        )
                except Exception as exc:
                    _record_error(f"Telegram send failed: {exc}")


def run_worker_tick() -> None:
    """Execute one full worker cycle safely without crashing the web app."""
    worker_state["last_run_at"] = datetime.now()
    worker_state["total_runs"] += 1

    if worker_state["enabled"]:
        try:
            run_allocation_cycle()
        except Exception as exc:
            _record_error(f"Auto-allocation error: {exc}")

    try:
        with service_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("CALL escalate_stale_alerts(2)")
    except Exception as exc:
        _record_error(f"Escalation error: {exc}")

    try:
        _send_telegram_notifications()
    except Exception as exc:
        _record_error(f"External notification error: {exc}")


async def _worker_loop(stop_event: asyncio.Event) -> None:
    while not stop_event.is_set():
        await asyncio.to_thread(run_worker_tick)
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=60.0)
        except asyncio.TimeoutError:
            continue


async def start_worker() -> None:
    global _worker_task, _stop_event
    if _worker_task is None or _worker_task.done():
        _stop_event = asyncio.Event()
        _worker_task = asyncio.create_task(_worker_loop(_stop_event))


async def stop_worker() -> None:
    global _worker_task, _stop_event
    if _stop_event is not None:
        _stop_event.set()
    if _worker_task is not None:
        _worker_task.cancel()
        try:
            await _worker_task
        except asyncio.CancelledError:
            pass
        _worker_task = None
