"""Public authentication routes: login, logout, and root redirect."""

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

from app import sql_queries
from app.db import service_conn
from app.security import (
    clear_login_failures,
    get_current_user,
    is_rate_limited,
    record_login_failure,
    verify_csrf,
    verify_password,
)
from app.templating import base_context, templates

router = APIRouter()


def _home_for_role(role: str) -> str:
    return "/supervisor" if role == "supervisor" else "/tech"


@router.get("/")
def root(request: Request):
    user = get_current_user(request)
    if user:
        return RedirectResponse(url=_home_for_role(user["role"]), status_code=303)
    return RedirectResponse(url="/login", status_code=303)


@router.get("/login")
def login_page(request: Request):
    user = get_current_user(request)
    if user:
        return RedirectResponse(url=_home_for_role(user["role"]), status_code=303)
    return templates.TemplateResponse(
        request,
        "auth/login.html",
        base_context(request, error=None, username_input=""),
    )


@router.post("/login")
def login_submit(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    csrf_token: str = Form(...),
):
    verify_csrf(request, csrf_token)
    clean_username = username.strip()

    if is_rate_limited(clean_username):
        return templates.TemplateResponse(
            request,
            "auth/login.html",
            base_context(
                request,
                error="Too many failed login attempts. Please wait a minute and try again.",
                username_input=clean_username,
            ),
            status_code=429,
        )

    with service_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql_queries.GET_USER_FOR_LOGIN, (clean_username,))
            row = cur.fetchone()

    if not row or not verify_password(password, row["password_hash"]):
        record_login_failure(clean_username)
        return templates.TemplateResponse(
            request,
            "auth/login.html",
            base_context(
                request,
                error="Invalid username or password.",
                username_input=clean_username,
            ),
            status_code=401,
        )

    clear_login_failures(clean_username)
    request.session["user"] = {
        "user_id": row["user_id"],
        "username": row["username"],
        "role": row["role"],
    }
    return RedirectResponse(url=_home_for_role(row["role"]), status_code=303)


@router.post("/logout")
def logout_submit(request: Request, csrf_token: str = Form(...)):
    verify_csrf(request, csrf_token)
    request.session.clear()
    return RedirectResponse(url="/login", status_code=303)
