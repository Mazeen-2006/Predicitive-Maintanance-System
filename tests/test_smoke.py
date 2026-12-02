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
        assert client.get("/tech/jobs/58/print").status_code == 404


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
            "/alerts/14/trace",
            "/allocation",
            "/schedule",
            "/technicians",
            "/inventory",
            "/inventory/ledger",
            "/analytics",
            "/cost",
            "/sla",
            "/models",
            "/audit",
            "/lab",
            "/reports/daily",
            "/search?q=model",
            "/system",
            "/notifications",
            "/notifications/badge",
        ]
        for path in pages:
            res = client.get(path)
            assert res.status_code == 200, f"{path} returned {res.status_code}"

        for qkey in ("open_alerts", "tech_jobs", "stock_ledger", "notes_ft", "mongo_telemetry", "mongo_predictions"):
            res = client.get(f"/lab?qkey={qkey}")
            assert res.status_code == 200, f"/lab?qkey={qkey} returned {res.status_code}"

        for csv_path in ("/alerts/export", "/schedule/export", "/inventory/ledger/export", "/cost/export", "/technicians/export"):
            res = client.get(csv_path)
            assert res.status_code == 200, f"{csv_path} returned {res.status_code}"
            assert "text/csv" in res.headers.get("content-type", "")


def test_notification_bell_matches_notifications_page_unread_count():
    """V2 Section 0.1: bell unread count must equal unread rows on /notifications for both roles."""
    for username in ("r.sharma", "m.khan"):
        with TestClient(app) as client:
            _login(client, username)
            badge_html = client.get("/notifications/badge").text
            m = re.search(r'<span class="bell-count">(\d+)</span>', badge_html)
            bell_count = int(m.group(1)) if m else 0

            notif_html = client.get("/notifications").text
            unread_cards = notif_html.count("notif-unread")
            assert bell_count == unread_cards, (
                f"Mismatch for {username}: bell={bell_count} vs page={unread_cards}"
            )


def test_pwa_manifest_and_icon():
    with TestClient(app) as client:
        assert client.get("/static/manifest.webmanifest").status_code == 200
        assert client.get("/static/icons/icon.svg").status_code == 200


def test_api_telemetry_and_score_now_role_guard():
    with TestClient(app) as tech_client:
        _login(tech_client, "m.khan")
        r = tech_client.post(
            "/api/telemetry",
            json={"machine_id": 1, "volt": 170, "rotate": 450, "pressure": 100, "vibration": 40},
        )
        assert r.status_code == 403
        r2 = tech_client.post("/api/score-now", json={"machine_id": 1})
        assert r2.status_code == 403


def test_all_technician_pages_return_200():
    with TestClient(app) as client:
        _login(client, "m.khan")
        pages = [
            "/tech",
            "/tech/jobs/58",
            "/tech/jobs/58/print",
            "/tech/history",
            "/tech/profile",
            "/notifications",
            "/notifications/badge",
        ]
        for path in pages:
            res = client.get(path)
            assert res.status_code == 200, f"{path} returned {res.status_code}"


def test_notification_bell_matches_notifications_page_unread_count():
    """V2 Section 0.1: bell unread count must equal unread rows on /notifications for both roles."""
    for username in ("r.sharma", "m.khan"):
        with TestClient(app) as client:
            _login(client, username)
            badge_html = client.get("/notifications/badge").text
            m = re.search(r'<span class="bell-count">(\d+)</span>', badge_html)
            bell_count = int(m.group(1)) if m else 0

            notif_html = client.get("/notifications").text
            unread_cards = notif_html.count("notif-unread")
            assert bell_count == unread_cards, (
                f"Mismatch for {username}: bell={bell_count} vs page={unread_cards}"
            )


def test_pwa_manifest_and_icon():
    with TestClient(app) as client:
        assert client.get("/static/manifest.webmanifest").status_code == 200
        assert client.get("/static/icons/icon.svg").status_code == 200


def test_api_telemetry_and_score_now_role_guard():
    with TestClient(app) as tech_client:
        _login(tech_client, "m.khan")
        r = tech_client.post(
            "/api/telemetry",
            json={"machine_id": 1, "volt": 170, "rotate": 450, "pressure": 100, "vibration": 40},
        )
        assert r.status_code == 403
        r2 = tech_client.post("/api/score-now", json={"machine_id": 1})
        assert r2.status_code == 403
