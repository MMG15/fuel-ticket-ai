"""Data contracts for fuel tickets.

Every value the vision model extracts goes through these models before it
touches the database, so a bad read is rejected instead of silently stored.
"""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field, model_validator

# Allowed gap between liters * price and the printed total (rounding on tickets).
TOTAL_TOLERANCE = 0.02  # 2 %


class TicketExtraction(BaseModel):
    """What the model must return for one ticket photo."""

    station_name: str = Field(description="Gas station name as printed on the ticket")
    ticket_date: date = Field(description="Date printed on the ticket")
    liters: float = Field(gt=0, description="Liters of fuel dispensed")
    price_per_liter: float = Field(gt=0, description="Unit price per liter")
    total_amount: float = Field(gt=0, description="Total amount paid")
    odometer_km: int | None = Field(
        default=None, ge=0, description="Odometer reading if handwritten or printed, else null"
    )
    station_lat: float | None = Field(default=None, ge=-90, le=90)
    station_lon: float | None = Field(default=None, ge=-180, le=180)


class FuelTicket(TicketExtraction):
    """An extraction that also passed the business rules."""

    @model_validator(mode="after")
    def total_matches_liters_times_price(self) -> FuelTicket:
        expected = self.liters * self.price_per_liter
        if abs(expected - self.total_amount) > TOTAL_TOLERANCE * self.total_amount:
            raise ValueError(
                f"total_amount {self.total_amount} does not match "
                f"liters * price_per_liter = {expected:.2f}"
            )
        return self


class TicketOut(BaseModel):
    id: int
    truck_id: str
    loaded: bool
    status: str
    ticket: FuelTicket | None = None
    review_reason: str | None = None
    alerts: list[str] = []


class ConsumptionOut(BaseModel):
    truck_id: str
    loaded_l_per_100km: float | None
    empty_l_per_100km: float | None
    tickets_counted: int
