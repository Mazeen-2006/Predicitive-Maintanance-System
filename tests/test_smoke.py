"""Smoke tests for the Predictive Maintenance web application."""

import re
from fastapi.testclient import TestClient

from app.main import app


def _extract_csrf(html: str) -> str:
    m = re.search(r'name="csrf_token" value="([^"]+)"', html)
    assert m, "CSRF token not found in page"
    return m.group(1)


def _login(client: TestClient, username: str, password: str = "demo123"):
    r = client.get("/login")
    assert r.status_code == 200
    csrf = _extract_csrf(r.text)
    resp = client.post(
        "/login",
        data={"username": username, "password": password, "csrf_token": csrf},
        follow_redirects=False,
    )
    return resp


def test_login_and_role_guards():
    with TestClient(app) as sup_client:
        r = _login(sup_client, "r.sharma")
        assert r.status_code == 303
        assert r.headers["location"] == "/supervisor"
        assert sup_client.get("/tech").status_code == 403

    with TestClient(app) as tech_client:
        r = _login(tech_client, "m.khan")
        assert r.status_code == 303
        assert r.headers["location"] == "/tech"
        for forbidden in ["/supervisor", "/alerts", "/allocation", "/analytics", "/inventory", "/system"]:
            assert tech_client.get(forbidden).status_code == 403


def test_technician_cannot_open_other_technicians_job():
    with TestClient(app) as client:
        _login(client, "t.rao")
        # Job #58 belongs to m.khan in demo data; row-level security via v_my_jobs hides it from t.rao
        res = client.get("/tech/jobs/58")
        assert res.status_code == 404


def test_all_supervisor_pages_return_200():
    with TestClient(app) as client:
        _login(client, "r.sharma")
        pages = [
            "/supervisor",
            "/supervisor/alert-feed",
            "/machines",
            "/machines/1",
            "/alerts",
            "/alerts/14",
            "/allocation",
            "/schedule",
            "/technicians",
            "/inventory",
            "/analytics",
            "/models",
            "/audit",
            "/system",
            "/notifications",
            "/notifications/badge",
        ]
        for path in pages:
            res = client.get(path)
            assert res.status_code == 200, f"{path} returned {res.status_code}"


def test_all_technician_pages_return_200():
    with TestClient(app) as client:
        _login(client, "m.khan")
        pages = [
            "/tech",
            "/tech/jobs/58",
            "/tech/history",
            "/tech/profile",
            "/notifications",
            "/notifications/badge",
        ]
        for path in pages:
            res = client.get(path)
            assert res.status_code == 200, f"{path} returned {res.status_code}"
