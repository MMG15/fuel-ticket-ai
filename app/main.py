"""FastAPI service: upload a ticket photo, get it validated, stored and checked."""

from __future__ import annotations

import os
from pathlib import Path
from statistics import median

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from sqlalchemy import select

from app.anomaly import Refuel, consumption_alert, consumption_series, gps_alert
from app.db import TicketRow, make_session_factory
from app.extractor import ClaudeExtractor, Extractor, FakeExtractor
from app.schemas import ConsumptionOut, TicketOut


def default_extractor() -> Extractor:
    if os.getenv("EXTRACTOR", "fake") == "claude":
        return ClaudeExtractor()
    return FakeExtractor(Path(os.getenv("LABELS_DIR", "sample_data/labels")))


def create_app(session_factory=None, extractor: Extractor | None = None) -> FastAPI:
    app = FastAPI(title="Fuel Ticket AI", version="0.1.0")
    sessions = session_factory or make_session_factory()
    ticket_extractor = extractor or default_extractor()

    def get_db():
        db = sessions()
        try:
            yield db
        finally:
            db.close()

    def history(db, truck_id: str) -> list[Refuel]:
        rows = db.scalars(
            select(TicketRow).where(
                TicketRow.truck_id == truck_id,
                TicketRow.status == "accepted",
                TicketRow.odometer_km.is_not(None),
            )
        ).all()
        return [Refuel(r.odometer_km, r.liters, r.loaded) for r in rows]

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.post("/tickets", response_model=TicketOut, status_code=201)
    async def upload_ticket(
        image: UploadFile = File(...),
        truck_id: str = Form(...),
        loaded: bool = Form(...),
        truck_lat: float | None = Form(None),
        truck_lon: float | None = Form(None),
        db=Depends(get_db),
    ):
        content = await image.read()
        if not content:
            raise HTTPException(400, "empty image")
        result = ticket_extractor.extract(content, image.filename or "ticket.jpg")

        row = TicketRow(truck_id=truck_id, loaded=loaded, alerts=[])
        alerts: list[str] = []
        if result.ticket is None:
            row.status, row.review_reason = "needs_review", result.review_reason
        else:
            t = result.ticket
            row.status = "accepted"
            row.station_name, row.ticket_date = t.station_name, t.ticket_date
            row.liters, row.price_per_liter = t.liters, t.price_per_liter
            row.total_amount, row.odometer_km = t.total_amount, t.odometer_km
            if t.odometer_km is not None:
                msg = consumption_alert(history(db, truck_id),
                                        Refuel(t.odometer_km, t.liters, loaded))
                if msg:
                    alerts.append(msg)
            station = (t.station_lat, t.station_lon) if t.station_lat is not None else None
            truck = (truck_lat, truck_lon) if truck_lat is not None else None
            msg = gps_alert(station, truck)
            if msg:
                alerts.append(msg)
        row.alerts = alerts
        db.add(row)
        db.commit()
        return TicketOut(id=row.id, truck_id=truck_id, loaded=loaded, status=row.status,
                         ticket=result.ticket, review_reason=row.review_reason, alerts=alerts)

    @app.get("/trucks/{truck_id}/consumption", response_model=ConsumptionOut)
    def truck_consumption(truck_id: str, db=Depends(get_db)):
        refuels = history(db, truck_id)
        loaded, empty = consumption_series(refuels, True), consumption_series(refuels, False)
        return ConsumptionOut(
            truck_id=truck_id,
            loaded_l_per_100km=round(median(loaded), 1) if loaded else None,
            empty_l_per_100km=round(median(empty), 1) if empty else None,
            tickets_counted=len(refuels),
        )

    @app.get("/alerts")
    def list_alerts(db=Depends(get_db)):
        rows = db.scalars(select(TicketRow).order_by(TicketRow.id)).all()
        return [
            {"ticket_id": r.id, "truck_id": r.truck_id,
             "alerts": r.alerts, "review_reason": r.review_reason}
            for r in rows if r.alerts or r.status == "needs_review"
        ]

    return app


app = create_app()
