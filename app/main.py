"""FastAPI application entry point."""

from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from app import config, worker
from app.routers import auth, notifications, supervisor, technician
from app.security import NotAuthenticatedError
from app.templating import base_context, templates

BASE_DIR = Path(__file__).resolve().parent


@asynccontextmanager
async def lifespan(app: FastAPI):
    await worker.start_worker()
    try:
        yield
    finally:
        await worker.stop_worker()


app = FastAPI(title="Predictive Maintenance Portal", lifespan=lifespan)

# Signed cookie session with SameSite=Lax per section 9
app.add_middleware(
    SessionMiddleware,
    secret_key=config.SESSION_SECRET,
    same_site="lax",
    https_only=False,
)

app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")

app.include_router(auth.router)
app.include_router(notifications.router)
app.include_router(technician.router)
app.include_router(supervisor.router)


# ---------------------------------------------------------------------------
# Reserved for later (owner's assistant will provide):
#   - POST /api/telemetry : live telemetry intake endpoint
#   - "score now" action
# Do not implement here.
# ---------------------------------------------------------------------------


@app.exception_handler(NotAuthenticatedError)
def handle_unauthenticated(request: Request, exc: NotAuthenticatedError):
    return RedirectResponse(url="/login", status_code=303)


@app.exception_handler(403)
def handle_forbidden(request: Request, exc: HTTPException):
    return templates.TemplateResponse(
        request,
        "errors/403.html",
        base_context(request, detail=getattr(exc, "detail", "Access denied.")),
        status_code=403,
    )


@app.exception_handler(404)
def handle_not_found(request: Request, exc: HTTPException):
    return templates.TemplateResponse(
        request,
        "errors/404.html",
        base_context(request, detail=getattr(exc, "detail", "Page not found.")),
        status_code=404,
    )


@app.exception_handler(500)
def handle_server_error(request: Request, exc: Exception):
    return templates.TemplateResponse(
        request,
        "errors/500.html",
        base_context(request),
        status_code=500,
    )
