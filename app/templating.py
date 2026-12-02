"""Shared Jinja2 templates configuration and formatting filters."""

from datetime import datetime
from pathlib import Path
from fastapi import Request
from fastapi.templating import Jinja2Templates

from app.security import get_csrf_token, get_current_user, pop_flashes

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


def fmt_dt(value: datetime | None) -> str:
    """Format datetimes as 'DD Mon YYYY HH:MM' per section 9 of the spec."""
    if value is None:
        return "—"
    if isinstance(value, str):
        return value
    return value.strftime("%d %b %Y %H:%M")


def fmt_pct(value) -> str:
    """Format a 0..1 risk score as an integer percentage."""
    if value is None:
        return "—"
    return f"{round(float(value) * 100)}%"


templates.env.filters["fmt_dt"] = fmt_dt
templates.env.filters["fmt_pct"] = fmt_pct


def base_context(request: Request, **extra) -> dict:
    """Common template context for all pages."""
    ctx = {
        "request": request,
        "user": get_current_user(request),
        "csrf_token": get_csrf_token(request),
        "flashes": pop_flashes(request),
    }
    ctx.update(extra)
    return ctx
