import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.db import make_session_factory
from app.extractor import FakeExtractor
from app.main import create_app

SAMPLES = Path(__file__).resolve().parents[1] / "sample_data"


@pytest.fixture()
def client(tmp_path):
    if not (SAMPLES / "trips.json").exists():
        pytest.skip("run scripts/make_samples.py first")
    sessions = make_session_factory(f"sqlite:///{tmp_path / 'test.db'}")
    app = create_app(sessions, FakeExtractor(SAMPLES / "labels"))
    return TestClient(app)


def upload(client, trip):
    image = (SAMPLES / "tickets" / trip["file"]).read_bytes()
    return client.post(
        "/tickets",
        files={"image": (trip["file"], image, "image/png")},
        data={"truck_id": trip["truck_id"], "loaded": str(trip["loaded"]).lower(),
              "truck_lat": trip["truck_lat"], "truck_lon": trip["truck_lon"]},
    )


def test_full_flow_flags_the_planted_anomalies(client):
    trips = json.loads((SAMPLES / "trips.json").read_text())
    for trip in trips:
        assert upload(client, trip).status_code == 201

    alerts = client.get("/alerts").json()
    flagged: dict[str, str] = {}
    for a in alerts:
        flagged[a["truck_id"]] = flagged.get(a["truck_id"], "") + " ".join(a["alerts"])
    assert "km away" in flagged["TRK-01"]          # GPS mismatch planted in make_samples
    assert "above the" in flagged["TRK-02"]        # consumption spike planted

    stats = client.get("/trucks/TRK-01/consumption").json()
    assert stats["tickets_counted"] == 8
    assert stats["loaded_l_per_100km"] > stats["empty_l_per_100km"]


def test_unlabeled_image_goes_to_review(client):
    r = client.post("/tickets", files={"image": ("unknown.png", b"x", "image/png")},
                    data={"truck_id": "TRK-09", "loaded": "true"})
    assert r.status_code == 201
    assert r.json()["status"] == "needs_review"


def test_empty_upload_rejected(client):
    r = client.post("/tickets", files={"image": ("e.png", b"", "image/png")},
                    data={"truck_id": "TRK-09", "loaded": "true"})
    assert r.status_code == 400
