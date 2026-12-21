# Fuel Ticket AI

Turn a photo of a fuel ticket into validated data, then flag suspicious refuels.

This is a public, self-contained version of a system I'm building as a freelancer for a
trucking company with a fleet of ~60 trucks. Drivers were sending photos of paper fuel
tickets, someone typed them in by hand, and nobody could tell when a refuel didn't add up.
**All data in this repository is synthetic.** No client code or data is included.

```
photo ──► Claude (vision + structured output) ──► Pydantic rules ──► PostgreSQL
                                                     │                   │
                                         fails? ─► needs_review     consumption per truck
                                                                     (loaded vs empty trips)
                                                                          │
                                                       alerts: consumption spike · GPS mismatch
```

## What it does

| Step | How |
|---|---|
| Extract | `ClaudeExtractor` sends the image to `claude-opus-5-5` with `messages.parse()` and a Pydantic schema, so the response is typed JSON instead of free text. |
| Validate | `FuelTicket` rejects reads that break business rules (e.g. `liters × price ≠ total`). A bad read goes to `needs_review` instead of the database. |
| Store | SQLAlchemy models; SQLite locally, PostgreSQL in Docker. |
| Analyse | Consumption in L/100km per truck, **split by loaded vs empty trips**, compared to the truck's own median. |
| Alert | Refuel > 25 % above baseline, odometer going backwards, or truck GPS > 2 km from the station. |
| Evaluate | `evals/run_eval.py` measures field-level accuracy against a labeled ticket set. |

## Run it

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
python scripts/make_samples.py      # 16 synthetic tickets, 2 trucks, 2 planted anomalies
pytest -q                           # 15 tests
uvicorn app.main:app --reload       # http://localhost:8000/docs
```

Upload a ticket:

```bash
curl -F image=@sample_data/tickets/ticket_01.png -F truck_id=TRK-01 -F loaded=true \
     http://localhost:8000/tickets
```

Endpoints: `POST /tickets`, `GET /trucks/{id}/consumption`, `GET /alerts`, `GET /health`.

### With Docker (API + PostgreSQL)

```bash
docker compose up --build
```

### With the real model

By default the app uses `FakeExtractor`, which reads the ground-truth labels, so everything
runs offline and free. To call Claude:

```bash
ant auth login            # or set ANTHROPIC_API_KEY
EXTRACTOR=claude uvicorn app.main:app
python -m evals.run_eval --live   # accuracy of the model on the sample tickets (costs tokens)
```

## Design decisions

- **Structured output + validation, not regex on model text.** The schema is the contract;
  the validator is the safety net. The model can misread a digit; the math check catches it.
- **Human in the loop.** Anything that fails validation, or that the model can't read, is
  stored as `needs_review` with the reason, never dropped and never guessed.
- **Loaded vs empty baselines.** A loaded truck burns ~30 % more fuel; one shared baseline
  would hide theft on empty trips and cause false alarms on loaded ones.
- **Testable core.** Anomaly rules are pure functions; the Claude client is injected, so
  tests run without network or credentials.

## CI

GitHub Actions runs lint (ruff), tests, the offline eval and a Docker build on every push.

## Stack

Python 3.13 · FastAPI · Pydantic v2 · SQLAlchemy 2 · PostgreSQL · Anthropic SDK (Claude
vision, structured outputs) · pytest · ruff · Docker · GitHub Actions

## Roadmap

- Image pre-processing (deskew, contrast) before extraction for low-quality photos
- Run the live eval on real-world photo variations (blur, glare, handwriting)
- Dashboard for the back-office review queue
