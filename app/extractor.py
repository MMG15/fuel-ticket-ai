"""Turn a ticket photo into a validated FuelTicket.

ClaudeExtractor sends the image to Claude with a structured-output schema.
FakeExtractor reads labels from disk, so tests, evals and the demo run
without an API key.
"""

from __future__ import annotations

import base64
import json
import mimetypes
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from pydantic import ValidationError

from app.schemas import FuelTicket, TicketExtraction

MODEL = "claude-opus-5-5"

SYSTEM_PROMPT = (
    "You read photos of fuel tickets from Argentine gas stations for a trucking "
    "company. Extract exactly what is printed. Numbers use a comma as decimal "
    "separator on most tickets; return them as plain decimals. If a field is not "
    "visible, return null instead of guessing."
)


@dataclass
class ExtractionResult:
    ticket: FuelTicket | None
    review_reason: str | None = None  # set when a human must check the ticket


class Extractor(Protocol):
    def extract(self, image_bytes: bytes, filename: str) -> ExtractionResult: ...


def _validate(raw: TicketExtraction | dict) -> ExtractionResult:
    data = raw.model_dump() if isinstance(raw, TicketExtraction) else raw
    try:
        return ExtractionResult(ticket=FuelTicket.model_validate(data))
    except ValidationError as exc:
        first = exc.errors()[0]
        return ExtractionResult(ticket=None, review_reason=f"validation: {first['msg']}")


class ClaudeExtractor:
    def __init__(self, client=None, model: str = MODEL):
        import anthropic

        self.client = client or anthropic.Anthropic()
        self.model = model

    def extract(self, image_bytes: bytes, filename: str) -> ExtractionResult:
        media_type = mimetypes.guess_type(filename)[0] or "image/jpeg"
        response = self.client.messages.parse(
            model=self.model,
            max_tokens=4096,
            system=SYSTEM_PROMPT,
            output_config={"effort": "low"},  # simple extraction: low effort is enough
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": media_type,
                                "data": base64.standard_b64encode(image_bytes).decode(),
                            },
                        },
                        {"type": "text", "text": "Extract the fuel ticket fields."},
                    ],
                }
            ],
            output_format=TicketExtraction,
        )
        if response.stop_reason == "refusal":
            return ExtractionResult(ticket=None, review_reason="model refused the image")
        if response.parsed_output is None:
            return ExtractionResult(ticket=None, review_reason="model returned no data")
        return _validate(response.parsed_output)


class FakeExtractor:
    """Looks up `<image stem>.json` next to the image (used for demo/tests/evals)."""

    def __init__(self, labels_dir: Path):
        self.labels_dir = Path(labels_dir)

    def extract(self, image_bytes: bytes, filename: str) -> ExtractionResult:
        label = self.labels_dir / f"{Path(filename).stem}.json"
        if not label.exists():
            return ExtractionResult(ticket=None, review_reason="no label for this image")
        return _validate(json.loads(label.read_text(encoding="utf-8")))
