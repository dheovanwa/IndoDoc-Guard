from fastapi.testclient import TestClient

from app import main


def test_health_returns_200_when_db_ok(monkeypatch) -> None:
    monkeypatch.setattr(main, "_check_db", lambda: True)
    monkeypatch.setattr(main, "_check_ocr_ready", lambda: False)

    client = TestClient(main.app)
    resp = client.get("/health")

    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "database": "ok", "ocr_ready": False}


def test_health_returns_503_when_db_unreachable(monkeypatch) -> None:
    monkeypatch.setattr(main, "_check_db", lambda: False)
    monkeypatch.setattr(main, "_check_ocr_ready", lambda: True)

    client = TestClient(main.app)
    resp = client.get("/health")

    assert resp.status_code == 503
    assert resp.json() == {"status": "degraded", "database": "error", "ocr_ready": True}
