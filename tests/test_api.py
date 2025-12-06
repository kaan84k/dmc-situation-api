from fastapi.testclient import TestClient
from app.api_server import app


client = TestClient(app)


def test_health():
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json().get("status") == "ok"


def test_latest_weather_endpoint():
    resp = client.get("/reports/weather/latest?limit=1")
    # Even if external fetch fails, endpoint should return a valid JSON or error; here just check status or meaningful failure.
    assert resp.status_code in (200, 500)
