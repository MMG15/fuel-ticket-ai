from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.anomaly import Refuel, consumption_alert, gps_alert, l_per_100km
from app.extractor import ClaudeExtractor
from app.schemas import FuelTicket, TicketExtraction

GOOD = dict(station_name="YPF", ticket_date="2026-11-02", liters=200.0,
            price_per_liter=1450.0, total_amount=290_000.0, odometer_km=120_500)


def test_valid_ticket_passes():
    assert FuelTicket.model_validate(GOOD).liters == 200.0


def test_total_mismatch_is_rejected():
    with pytest.raises(ValidationError, match="does not match"):
        FuelTicket.model_validate({**GOOD, "total_amount": 350_000.0})


def test_negative_liters_rejected():
    with pytest.raises(ValidationError):
        FuelTicket.model_validate({**GOOD, "liters": -5})


def test_l_per_100km():
    assert l_per_100km(36, 100) == 36
    assert l_per_100km(10, 0) is None


def history(loaded=True):
    # 4 refuels at ~36 L/100km over 500 km legs
    return [Refuel(100_000 + i * 500, 180.0, loaded) for i in range(5)]


def test_normal_refuel_has_no_alert():
    assert consumption_alert(history(), Refuel(102_500, 185.0, True)) is None


def test_high_consumption_alerts():
    msg = consumption_alert(history(), Refuel(102_500, 260.0, True))
    assert msg and "above the loaded baseline" in msg


def test_loaded_and_empty_baselines_are_separate():
    # an empty-trip baseline does not exist yet, so no alert
    assert consumption_alert(history(loaded=True), Refuel(102_500, 260.0, False)) is None


def test_odometer_going_backwards_alerts():
    assert "odometer" in consumption_alert(history(), Refuel(99_000, 100.0, True))


def test_gps_far_from_station_alerts():
    assert gps_alert((-31.5375, -68.5364), (-31.3375, -68.5364))
    assert gps_alert((-31.5375, -68.5364), (-31.5380, -68.5360)) is None
    assert gps_alert(None, (-31.5, -68.5)) is None


class FakeMessages:
    def __init__(self, response):
        self.response, self.kwargs = response, None

    def parse(self, **kwargs):
        self.kwargs = kwargs
        return self.response


def test_claude_extractor_builds_request_and_validates():
    messages = FakeMessages(SimpleNamespace(
        stop_reason="end_turn", parsed_output=TicketExtraction.model_validate(GOOD)))
    result = ClaudeExtractor(client=SimpleNamespace(messages=messages)).extract(b"img", "t.png")
    assert result.ticket and result.ticket.total_amount == 290_000.0
    assert messages.kwargs["output_format"] is TicketExtraction
    assert messages.kwargs["messages"][0]["content"][0]["source"]["media_type"] == "image/png"


def test_claude_extractor_sends_bad_math_to_review():
    bad = TicketExtraction.model_validate({**GOOD, "total_amount": 1.0})
    messages = FakeMessages(SimpleNamespace(stop_reason="end_turn", parsed_output=bad))
    result = ClaudeExtractor(client=SimpleNamespace(messages=messages)).extract(b"img", "t.jpg")
    assert result.ticket is None and "validation" in result.review_reason


def test_claude_extractor_handles_refusal():
    messages = FakeMessages(SimpleNamespace(stop_reason="refusal", parsed_output=None))
    result = ClaudeExtractor(client=SimpleNamespace(messages=messages)).extract(b"img", "t.jpg")
    assert result.ticket is None and "refused" in result.review_reason
