"""Field-level accuracy of an extractor against the labeled sample tickets.

  python -m evals.run_eval            # FakeExtractor (free, checks the harness)
  python -m evals.run_eval --live     # ClaudeExtractor (calls the API, costs money)
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.extractor import ClaudeExtractor, FakeExtractor

ROOT = Path(__file__).resolve().parents[1] / "sample_data"
FIELDS = ["station_name", "ticket_date", "liters", "price_per_liter",
          "total_amount", "odometer_km"]


def same(field: str, got, expected) -> bool:
    if got is None or expected is None:
        return got == expected
    if isinstance(expected, float):
        return abs(float(got) - expected) <= 0.01
    if field == "station_name":
        return str(got).strip().lower() == str(expected).strip().lower()
    return str(got) == str(expected)


def run(live: bool) -> dict:
    extractor = ClaudeExtractor() if live else FakeExtractor(ROOT / "labels")
    hits = {f: 0 for f in FIELDS}
    rejected, total = 0, 0
    for image in sorted((ROOT / "tickets").glob("*.png")):
        total += 1
        expected = json.loads((ROOT / "labels" / f"{image.stem}.json").read_text())
        result = extractor.extract(image.read_bytes(), image.name)
        if result.ticket is None:
            rejected += 1
            print(f"{image.name}: needs review ({result.review_reason})")
            continue
        got = result.ticket.model_dump(mode="json")
        for f in FIELDS:
            if same(f, got.get(f), expected.get(f)):
                hits[f] += 1
            else:
                print(f"{image.name}: {f} expected {expected.get(f)!r} got {got.get(f)!r}")
    report = {
        "tickets": total,
        "sent_to_review": rejected,
        "field_accuracy": {f: round(hits[f] / total, 3) for f in FIELDS},
    }
    report["all_fields_accuracy"] = round(sum(hits.values()) / (total * len(FIELDS)), 3)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="call Claude (needs credentials)")
    print(json.dumps(run(parser.parse_args().live), indent=2))
