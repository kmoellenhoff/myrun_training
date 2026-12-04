"""Oberflächendateien: Browser sollen nach einem Update keine alten JS-Module weiterverwenden (Cache-Control: no-cache)."""
from fastapi.testclient import TestClient
from test_web import make_config

from myrun_training.web.app import create_app


def test_static_files_revalidate_and_api_unchanged(tmp_path):
    app = create_app(make_config(tmp_path), sim=True, time_scale=30.0)
    with TestClient(app) as c:
        for path in ("/", "/app.js", "/chart.js", "/style.css"):
            r = c.get(path)
            assert r.status_code == 200, path
            assert r.headers["cache-control"] == "no-cache", path
            assert r.headers.get("etag"), path
        # Bedingte Anfrage liefert 304 (kein erneuter Download, aber immer geprüft)
        r = c.get("/chart.js")
        r2 = c.get("/chart.js", headers={"If-None-Match": r.headers["etag"]})
        assert r2.status_code == 304
        # API-Antworten bleiben, wie sie sind
        assert "no-cache" != c.get("/api/info").headers.get("cache-control", "")
